import json
from decimal import Decimal
from datetime import date
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.db.models import Sum, Count, F, DecimalField, ExpressionWrapper
from django.db.models.functions import TruncMonth

from .forms import LoginForm, UserProfileForm
from inventory.models import Product, InventoryMovement
from sales.models import Sale
from finance.models import FinancialMovement
from customers.models import CustomerDebt
from suppliers.models import SupplierDebt


def login_view(request):
    """
    Vista de autenticación de usuarios.
    """
    if request.user.is_authenticated:
        return redirect('core:dashboard')

    if request.method == 'POST':
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(request, username=username, password=password)
            if user is not None:
                login(request, user)
                user_name = user.get_full_name() or user.username
                role_display = user.profile.get_role_display() if hasattr(user, 'profile') else 'Usuario'
                messages.success(request, f'¡Bienvenido/a {user_name}! Has ingresado como {role_display}.')

                next_url = request.GET.get('next')
                if next_url and url_has_allowed_host_and_scheme(
                    url=next_url,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                ):
                    return redirect(next_url)
                return redirect('core:dashboard')
        else:
            messages.error(request, 'Usuario o contraseña incorrectos. Por favor, intente de nuevo.')
    else:
        form = LoginForm()

    return render(request, 'core/login.html', {'form': form})


@require_POST
def logout_view(request):
    """
    Cierre de sesión seguro mediante POST (protegido contra CSRF).
    """
    logout(request)
    messages.info(request, 'Ha cerrado sesión correctamente.')
    return redirect('core:login')


@login_required
def dashboard_view(request):
    """
    Panel de control principal del sistema StoreFlow.
    Muestra KPIs en tiempo real, valorización de inventario, gráficas financieras,
    alertas de stock bajo, últimos movimientos y actividad reciente.
    """
    today = timezone.localdate()
    start_of_month = today.replace(day=1)

    # 1. Inventario y valorización
    active_products = Product.objects.filter(is_active=True)
    cost_expr = ExpressionWrapper(
        F('stock') * F('cost_price'),
        output_field=DecimalField(max_digits=16, decimal_places=2),
    )
    sale_expr = ExpressionWrapper(
        F('stock') * F('sale_price'),
        output_field=DecimalField(max_digits=16, decimal_places=2),
    )
    inv_agg = active_products.aggregate(
        total_products=Count('id'),
        total_units=Sum('stock'),
        cost_value=Sum(cost_expr),
        sale_value=Sum(sale_expr),
    )
    low_stock_qs = active_products.select_related('category').filter(
        stock__lte=F('min_stock')
    ).order_by('stock', 'name')
    low_stock_count = low_stock_qs.count()
    low_stock_products = list(low_stock_qs[:6])

    # 2. Ventas de hoy y recientes
    sales_today_agg = Sale.objects.filter(
        date__date=today,
        status=Sale.STATUS_COMPLETED,
    ).aggregate(total=Sum('total'), count=Count('id'))
    sales_today = sales_today_agg['total'] or Decimal('0.00')
    sales_today_count = sales_today_agg['count'] or 0
    recent_sales = list(Sale.objects.select_related('customer', 'user').order_by('-date')[:6])

    # 3. Finanzas del mes actual
    month_fin = FinancialMovement.objects.filter(
        is_cancelled=False,
        date__date__gte=start_of_month,
    )
    income_month = month_fin.filter(
        movement_type=FinancialMovement.TYPE_INCOME
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    expenses_month = month_fin.filter(
        movement_type=FinancialMovement.TYPE_EXPENSE
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    estimated_profit = income_month - expenses_month

    # 4. Cartera (Cuentas por cobrar y pagar)
    pending_receivables_qs = CustomerDebt.objects.filter(is_paid=False, is_cancelled=False)
    pending_receivables = pending_receivables_qs.aggregate(
        total=Sum('pending_balance')
    )['total'] or Decimal('0.00')
    overdue_receivables_count = pending_receivables_qs.filter(due_date__lt=today).count()

    pending_payables_qs = SupplierDebt.objects.filter(is_paid=False, is_cancelled=False)
    pending_payables = pending_payables_qs.aggregate(
        total=Sum('pending_balance')
    )['total'] or Decimal('0.00')
    overdue_payables_count = pending_payables_qs.filter(due_date__lt=today).count()

    metrics = {
        'sales_today': sales_today,
        'sales_today_count': sales_today_count,
        'income_month': income_month,
        'expenses_month': expenses_month,
        'estimated_profit': estimated_profit,
        'total_products': inv_agg['total_products'] or 0,
        'inventory_total_units': inv_agg['total_units'] or 0,
        'inventory_cost_value': inv_agg['cost_value'] or Decimal('0.00'),
        'inventory_sale_value': inv_agg['sale_value'] or Decimal('0.00'),
        'low_stock_count': low_stock_count,
        'pending_receivables': pending_receivables,
        'overdue_receivables_count': overdue_receivables_count,
        'pending_payables': pending_payables,
        'overdue_payables_count': overdue_payables_count,
    }

    # 5. Gráfica de los últimos 6 meses con una sola agregación SQL (TruncMonth)
    month_names = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
    month_slots = []
    for i in range(5, -1, -1):
        total_months = today.year * 12 + (today.month - 1) - i
        year = total_months // 12
        month = total_months % 12 + 1
        month_slots.append((year, month))

    first_year, first_month = month_slots[0]
    six_months_start = date(first_year, first_month, 1)

    grouped_fin = (
        FinancialMovement.objects.filter(
            is_cancelled=False,
            date__date__gte=six_months_start,
        )
        .annotate(month_bucket=TruncMonth('date'))
        .values('month_bucket', 'movement_type')
        .annotate(total=Sum('amount'))
    )

    fin_lookup = {}
    for row in grouped_fin:
        bucket = row['month_bucket']
        if bucket:
            key = (bucket.year, bucket.month, row['movement_type'])
            fin_lookup[key] = float(row['total'] or 0)

    months_labels = []
    income_data = []
    expenses_data = []
    profit_data = []

    for year, month in month_slots:
        months_labels.append(f"{month_names[month - 1]} {year % 100:02d}")
        m_inc = fin_lookup.get((year, month, FinancialMovement.TYPE_INCOME), 0.0)
        m_exp = fin_lookup.get((year, month, FinancialMovement.TYPE_EXPENSE), 0.0)
        income_data.append(m_inc)
        expenses_data.append(m_exp)
        profit_data.append(round(m_inc - m_exp, 2))

    # 6. Últimos movimientos de inventario (Kardex)
    recent_inventory_movements = list(
        InventoryMovement.objects.select_related('product', 'user').order_by('-created_at')[:6]
    )

    # 7. Actividad reciente unificada (ventas, movimientos financieros y kardex)
    recent_activity = []
    for s in recent_sales[:4]:
        recent_activity.append({
            'timestamp': s.date,
            'icon': 'bi-receipt-cutoff',
            'badge_class': 'bg-success-subtle text-success' if s.status == Sale.STATUS_COMPLETED else 'bg-secondary-subtle text-secondary',
            'title': f'Venta #{s.invoice_number}',
            'detail': f"{s.customer.name if s.customer else 'Consumidor Final'} · ${s.total:,.2f}",
            'url': reverse('sales:sale_detail', kwargs={'pk': s.pk}),
            'user': s.user.get_full_name() or s.user.username,
        })

    for m in recent_inventory_movements[:4]:
        if m.movement_type == InventoryMovement.MOVEMENT_IN:
            icon, b_class, sign = 'bi-box-arrow-in-down', 'bg-info-subtle text-info', '+'
        elif m.movement_type == InventoryMovement.MOVEMENT_OUT:
            icon, b_class, sign = 'bi-box-arrow-up', 'bg-warning-subtle text-warning', '-'
        else:
            icon, b_class, sign = 'bi-sliders', 'bg-primary-subtle text-primary', '±'
        recent_activity.append({
            'timestamp': m.created_at,
            'icon': icon,
            'badge_class': b_class,
            'title': f'{m.get_movement_type_display()}: {m.product.name}',
            'detail': f'{sign}{m.quantity} uds (Stock: {m.new_stock}) · {m.reference}',
            'url': reverse('inventory:product_detail', kwargs={'pk': m.product_id}),
            'user': m.user.get_full_name() or m.user.username,
        })

    recent_fin = FinancialMovement.objects.select_related('category', 'user').filter(
        is_cancelled=False,
        sale__isnull=True,
    ).order_by('-date')[:4]
    for fm in recent_fin:
        is_inc = fm.movement_type == FinancialMovement.TYPE_INCOME
        recent_activity.append({
            'timestamp': fm.date,
            'icon': 'bi-arrow-down-left' if is_inc else 'bi-arrow-up-right',
            'badge_class': 'bg-success-subtle text-success' if is_inc else 'bg-danger-subtle text-danger',
            'title': f'{fm.category.name}',
            'detail': f"{'+' if is_inc else '-'}${fm.amount:,.2f} · {fm.description}",
            'url': reverse('finance:movement_list') if request.user.profile.is_admin else reverse('core:dashboard'),
            'user': fm.user.get_full_name() or fm.user.username,
        })

    recent_activity.sort(key=lambda item: item['timestamp'], reverse=True)
    recent_activity = recent_activity[:7]

    context = {
        'title': 'Dashboard Principal',
        'metrics': metrics,
        'recent_sales': recent_sales,
        'low_stock_products': low_stock_products,
        'recent_inventory_movements': recent_inventory_movements,
        'recent_activity': recent_activity,
        'months_labels_json': json.dumps(months_labels),
        'income_data_json': json.dumps(income_data),
        'expenses_data_json': json.dumps(expenses_data),
        'profit_data_json': json.dumps(profit_data),
    }

    return render(request, 'core/dashboard.html', context)


@login_required
def profile_view(request):
    """
    Vista para consultar y actualizar el perfil del usuario activo.
    """
    profile = request.user.profile
    if request.method == 'POST':
        form = UserProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Tu información de perfil ha sido actualizada exitosamente.')
            return redirect('core:profile')
    else:
        form = UserProfileForm(instance=profile)

    context = {
        'title': 'Mi Perfil',
        'form': form,
        'profile': profile,
    }
    return render(request, 'core/profile.html', context)
