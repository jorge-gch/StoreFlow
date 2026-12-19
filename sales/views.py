import json
import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.views.decorators.http import require_POST

from .models import Sale, SaleItem
from inventory.models import Product, Category, InventoryMovement
from customers.models import Customer
from core.decorators import admin_required


logger = logging.getLogger(__name__)
VALID_SALE_PAYMENT_METHODS = {choice[0] for choice in Sale.PAYMENT_METHOD_CHOICES}


@login_required
def pos_view(request):
    """
    Punto de Venta (POS) interactivo para registrar ventas con múltiples productos.
    """
    if request.method == 'POST':
        try:
            with transaction.atomic():
                customer_id = request.POST.get('customer_id')
                payment_method = request.POST.get('payment_method', Sale.PAYMENT_CASH)
                discount_raw = request.POST.get('discount', '0')
                notes = request.POST.get('notes', '').strip()
                due_date_raw = request.POST.get('due_date', '').strip()
                items_json = request.POST.get('items_json', '[]')

                if payment_method not in VALID_SALE_PAYMENT_METHODS:
                    raise ValueError('Método de pago inválido.')

                try:
                    items_data = json.loads(items_json)
                except json.JSONDecodeError:
                    raise ValueError('Formato de artículos inválido.')

                if not isinstance(items_data, list) or not items_data:
                    raise ValueError('Debe agregar al menos un producto a la venta.')

                try:
                    discount = Decimal(str(discount_raw or 0))
                except InvalidOperation:
                    raise ValueError('El descuento ingresado no es un número válido.')
                if not discount.is_finite() or discount < Decimal('0.00'):
                    raise ValueError('El descuento no puede ser negativo ni inválido.')

                due_date = None
                if due_date_raw:
                    try:
                        due_date = date.fromisoformat(due_date_raw)
                    except ValueError:
                        raise ValueError('La fecha de vencimiento ingresada no es válida.')

                customer = None
                if customer_id:
                    if not str(customer_id).isdigit():
                        raise ValueError('El cliente seleccionado no es válido.')
                    customer = Customer.objects.filter(id=int(customer_id), is_active=True).first()
                    if not customer:
                        raise ValueError('El cliente seleccionado no existe o está inactivo.')

                # Consolidar cantidades por producto para evitar duplicados en el carrito
                consolidated = {}
                for item in items_data:
                    if not isinstance(item, dict):
                        raise ValueError('Formato de artículos inválido.')
                    try:
                        prod_id = int(item.get('product_id'))
                        qty = int(item.get('quantity', 0))
                    except (TypeError, ValueError):
                        raise ValueError('Formato de artículos inválido.')
                    if prod_id <= 0:
                        raise ValueError('Formato de artículos inválido.')
                    if qty <= 0:
                        continue
                    consolidated[prod_id] = consolidated.get(prod_id, 0) + qty

                if not consolidated:
                    raise ValueError('Debe incluir al menos un producto con cantidad mayor a cero.')

                sale = Sale.objects.create(
                    invoice_number=Sale.generate_next_invoice_number(),
                    customer=customer,
                    user=request.user,
                    payment_method=payment_method,
                    discount=discount,
                    notes=notes
                )

                subtotal_calc = Decimal('0.00')

                for prod_id, qty in consolidated.items():
                    try:
                        product = Product.objects.select_for_update().get(id=prod_id, is_active=True)
                    except Product.DoesNotExist:
                        raise ValueError('Uno de los productos seleccionados no existe o fue desactivado.')

                    if product.stock < qty:
                        raise ValueError(
                            f"Stock insuficiente para '{product.name}'. Disponible: {product.stock}, solicitado: {qty}."
                        )

                    unit_price = product.sale_price
                    item_subtotal = unit_price * qty
                    subtotal_calc += item_subtotal

                    SaleItem.objects.create(
                        sale=sale,
                        product=product,
                        quantity=qty,
                        unit_price=unit_price,
                        subtotal=item_subtotal
                    )

                    product.adjust_stock(
                        quantity=qty,
                        movement_type=InventoryMovement.MOVEMENT_OUT,
                        reference=f"Venta Factura #{sale.invoice_number}",
                        user=request.user,
                        notes=f"Cliente: {customer.name if customer else 'Consumidor Final'}"
                    )

                if discount > subtotal_calc:
                    discount = subtotal_calc
                    sale.discount = discount

                sale.subtotal = subtotal_calc
                sale.total = max(Decimal('0.00'), subtotal_calc - discount)
                sale.save(update_fields=['subtotal', 'discount', 'total'])

                # Auto-crear cuenta por cobrar para ventas a crédito o pago parcial
                if payment_method in [Sale.PAYMENT_CREDIT, Sale.PAYMENT_PARTIAL]:
                    if not customer:
                        raise ValueError('Para ventas a crédito o pago parcial debe seleccionar un cliente registrado.')

                    from customers.models import CustomerDebt, CustomerPayment
                    try:
                        initial_payment = Decimal(str(request.POST.get('initial_payment', '0') or '0'))
                    except InvalidOperation:
                        raise ValueError('El abono inicial ingresado no es válido.')

                    if not initial_payment.is_finite() or initial_payment < Decimal('0.00'):
                        raise ValueError('El abono inicial no puede ser negativo ni inválido.')
                    if initial_payment > sale.total:
                        raise ValueError('El abono inicial no puede ser mayor al total de la venta.')

                    debt = CustomerDebt.objects.create(
                        customer=customer,
                        sale=sale,
                        total_amount=sale.total,
                        paid_amount=Decimal('0.00'),
                        pending_balance=sale.total,
                        due_date=due_date,
                    )
                    if payment_method == Sale.PAYMENT_PARTIAL and initial_payment > Decimal('0.00'):
                        debt.register_payment(
                            amount=initial_payment,
                            payment_method=CustomerPayment.PAYMENT_CASH,
                            user=request.user,
                            notes=f'Abono inicial en POS - Factura #{sale.invoice_number}',
                        )

                # Registrar movimiento financiero solo si entra dinero de contado/transferencia
                if payment_method in [Sale.PAYMENT_CASH, Sale.PAYMENT_TRANSFER] and sale.total > Decimal('0.00'):
                    from finance.models import FinancialCategory, FinancialMovement
                    category = FinancialCategory.get_or_create_system_category(
                        'Ventas de Contado', FinancialCategory.TYPE_INCOME
                    )
                    fin_method = (
                        FinancialMovement.PAYMENT_TRANSFER
                        if payment_method == Sale.PAYMENT_TRANSFER
                        else FinancialMovement.PAYMENT_CASH
                    )
                    FinancialMovement.objects.create(
                        movement_type=FinancialMovement.TYPE_INCOME,
                        category=category,
                        description=f"Venta Factura #{sale.invoice_number}" + (f" - {customer.name}" if customer else ""),
                        amount=sale.total,
                        payment_method=fin_method,
                        user=request.user,
                        sale=sale,
                    )

                messages.success(request, f'¡Venta #{sale.invoice_number} registrada exitosamente por ${sale.total:,.2f}!')
                return redirect('sales:sale_detail', pk=sale.pk)

        except ValueError as ve:
            messages.error(request, str(ve))
            return redirect('sales:pos')
        except Exception:
            logger.exception('Error inesperado al procesar venta en POS')
            messages.error(request, 'Ocurrió un error inesperado al procesar la venta. Intente nuevamente.')
            return redirect('sales:pos')

    products = Product.objects.filter(is_active=True, stock__gt=0).select_related('category')
    customers = Customer.objects.filter(is_active=True)
    categories = Category.objects.filter(is_active=True, products__is_active=True, products__stock__gt=0).distinct()

    products_catalog = [
        {
            'id': p.id,
            'name': p.name,
            'sku': p.sku,
            'category': p.category.name,
            'category_id': p.category_id,
            'price': float(p.sale_price),
            'stock': p.stock,
        }
        for p in products
    ]

    context = {
        'title': 'Punto de Venta (POS)',
        'customers': customers,
        'categories': categories,
        'products_catalog': products_catalog,
        'next_invoice': Sale.generate_next_invoice_number(),
    }
    return render(request, 'sales/pos.html', context)


@login_required
def sale_list(request):
    """
    Historial general de ventas con filtros de fecha, cliente, método de pago y estado.
    """
    search = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '')
    method_filter = request.GET.get('method', '')
    date_filter = request.GET.get('date', '')

    sales = Sale.objects.select_related('customer', 'user').all()

    if search:
        sales = sales.filter(
            Q(invoice_number__icontains=search) |
            Q(customer__name__icontains=search) |
            Q(user__username__icontains=search)
        )

    if status_filter:
        sales = sales.filter(status=status_filter)

    if method_filter:
        sales = sales.filter(payment_method=method_filter)

    if date_filter:
        try:
            parsed_date = date.fromisoformat(date_filter)
            sales = sales.filter(date__date=parsed_date)
        except ValueError:
            date_filter = ''

    total_amount = sales.filter(status=Sale.STATUS_COMPLETED).aggregate(total=Sum('total'))['total'] or Decimal('0.00')

    paginator = Paginator(sales, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'title': 'Historial de Ventas',
        'page_obj': page_obj,
        'search': search,
        'status_filter': status_filter,
        'method_filter': method_filter,
        'date_filter': date_filter,
        'total_amount': total_amount,
        'total_count': sales.count(),
    }
    return render(request, 'sales/sale_list.html', context)


@login_required
def sale_detail(request, pk):
    """
    Consulta detallada de una factura o recibo de venta.
    """
    sale = get_object_or_404(Sale.objects.select_related('customer', 'user'), pk=pk)
    items = sale.items.select_related('product').all()

    context = {
        'title': f'Factura #{sale.invoice_number}',
        'sale': sale,
        'items': items,
    }
    return render(request, 'sales/sale_detail.html', context)


@login_required
@admin_required
@require_POST
def sale_cancel(request, pk):
    """
    Anula una venta y devuelve automáticamente los productos al inventario.
    """
    sale = get_object_or_404(Sale, pk=pk)
    reason = request.POST.get('cancellation_reason', '').strip()
    if not reason:
        messages.error(request, 'Debe especificar el motivo de anulación de la venta.')
        return redirect('sales:sale_detail', pk=sale.pk)

    try:
        sale.cancel(user=request.user, reason=reason)
        messages.warning(
            request,
            f'La venta #{sale.invoice_number} ha sido anulada y las unidades fueron reincorporadas al inventario.'
        )
    except ValueError as e:
        messages.error(request, str(e))
    except Exception:
        logger.exception('Error inesperado al anular venta #%s', sale.pk)
        messages.error(request, 'Ocurrió un error inesperado al anular la venta.')

    return redirect('sales:sale_detail', pk=sale.pk)
