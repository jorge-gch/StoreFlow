import json
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from core.models import UserProfile
from customers.models import Customer, CustomerDebt, CustomerPayment
from inventory.models import Category, Product
from sales.models import Sale

class CustomerTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username='c_tester', password='Password123!')
        self.user.profile.role = UserProfile.ROLE_EMPLOYEE
        self.user.profile.save()

        self.customer = Customer.objects.create(
            name='Carlos Mendoza',
            document_id='12345678',
            phone='3001112233',
            email='carlos@correo.com'
        )

    def test_customer_creation(self):
        self.assertEqual(str(self.customer), 'Carlos Mendoza (12345678)')
        self.assertEqual(self.customer.total_purchases, 0)
        self.assertEqual(self.customer.total_debt, 0)

    def test_customer_list_view(self):
        self.client.login(username='c_tester', password='Password123!')
        response = self.client.get(reverse('customers:customer_list'), {'q': 'Mendoza'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Carlos Mendoza')
        self.assertContains(response, '3001112233')

    def test_customer_create_view(self):
        self.client.login(username='c_tester', password='Password123!')
        response = self.client.post(reverse('customers:customer_create'), {
            'name': 'Beatriz Pinzón',
            'document_id': '87654321',
            'phone': '3109998877',
            'email': 'betty@correo.com',
            'is_active': True,
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Customer.objects.filter(name='Beatriz Pinzón').exists())


class CustomerDebtTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_debt', password='Password123!')
        self.admin.profile.role = UserProfile.ROLE_ADMIN
        self.admin.profile.save()

        self.customer = Customer.objects.create(name='Test Cliente', phone='3001234567')
        self.category = Category.objects.create(name='General')
        self.product = Product.objects.create(
            name='Producto Test',
            sku='PROD-001',
            category=self.category,
            cost_price=Decimal('50.00'),
            sale_price=Decimal('100.00'),
            stock=10,
            min_stock=2,
        )
        self.sale = Sale.objects.create(
            invoice_number='FAC-TEST-001',
            customer=self.customer,
            user=self.admin,
            payment_method=Sale.PAYMENT_CREDIT,
            subtotal=Decimal('100.00'),
            total=Decimal('100.00'),
        )

    def test_create_and_register_partial_and_full_payment(self):
        debt = CustomerDebt.objects.create(
            customer=self.customer,
            sale=self.sale,
            total_amount=Decimal('100.00'),
            paid_amount=Decimal('0.00'),
            pending_balance=Decimal('100.00'),
        )
        debt.register_payment(
            amount=Decimal('60.00'),
            payment_method=CustomerPayment.PAYMENT_CASH,
            user=self.admin,
        )
        debt.refresh_from_db()
        self.assertEqual(debt.paid_amount, Decimal('60.00'))
        self.assertEqual(debt.pending_balance, Decimal('40.00'))
        self.assertFalse(debt.is_paid)

        debt.register_payment(
            amount=Decimal('40.00'),
            payment_method=CustomerPayment.PAYMENT_TRANSFER,
            user=self.admin,
        )
        debt.refresh_from_db()
        self.assertEqual(debt.pending_balance, Decimal('0.00'))
        self.assertTrue(debt.is_paid)

    def test_overpayment_and_zero_payment_raise_error(self):
        debt = CustomerDebt.objects.create(
            customer=self.customer,
            sale=self.sale,
            total_amount=Decimal('100.00'),
            paid_amount=Decimal('0.00'),
            pending_balance=Decimal('100.00'),
        )
        with self.assertRaises(ValueError):
            debt.register_payment(amount=Decimal('150.00'), payment_method=CustomerPayment.PAYMENT_CASH, user=self.admin)
        with self.assertRaises(ValueError):
            debt.register_payment(amount=Decimal('0.00'), payment_method=CustomerPayment.PAYMENT_CASH, user=self.admin)

    def test_credit_sale_pos_auto_creates_debt_and_cancel_cancels_debt(self):
        self.client.login(username='admin_debt', password='Password123!')
        response = self.client.post(reverse('sales:pos'), {
            'customer_id': self.customer.id,
            'payment_method': Sale.PAYMENT_CREDIT,
            'discount': '0',
            'items_json': json.dumps([{'product_id': self.product.id, 'quantity': 2}]),
        })
        self.assertEqual(response.status_code, 302)
        new_sale = Sale.objects.exclude(pk=self.sale.pk).first()
        self.assertIsNotNone(new_sale)
        self.assertTrue(hasattr(new_sale, 'debt'))
        self.assertEqual(new_sale.debt.pending_balance, Decimal('200.00'))

        # Registrar abono vía vista
        pay_res = self.client.post(reverse('customers:debt_register_payment', kwargs={'pk': new_sale.debt.pk}), {
            'amount': '50.00',
            'payment_method': CustomerPayment.PAYMENT_CASH,
            'notes': 'Primer abono',
        })
        self.assertEqual(pay_res.status_code, 302)
        new_sale.debt.refresh_from_db()
        self.assertEqual(new_sale.debt.pending_balance, Decimal('150.00'))

        # Anular venta debe anular la deuda
        new_sale.cancel(user=self.admin, reason='Error en factura')
        new_sale.debt.refresh_from_db()
        self.assertTrue(new_sale.debt.is_cancelled)

    def test_debt_due_date_update_and_overdue_filter(self):
        from datetime import date, timedelta
        debt = CustomerDebt.objects.create(
            customer=self.customer,
            sale=self.sale,
            total_amount=Decimal('100.00'),
            paid_amount=Decimal('25.00'),
            pending_balance=Decimal('75.00'),
        )
        self.assertEqual(debt.payment_progress, 25)

        self.client.login(username='admin_debt', password='Password123!')
        past_date = (date.today() - timedelta(days=3)).isoformat()
        res = self.client.post(
            reverse('customers:debt_update_due_date', kwargs={'pk': debt.pk}),
            {'due_date': past_date}
        )
        self.assertEqual(res.status_code, 302)
        debt.refresh_from_db()
        self.assertTrue(debt.is_overdue)

        list_res = self.client.get(reverse('customers:debt_list'), {'status': 'overdue'})
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(list_res.context['overdue_count'], 1)
        self.assertContains(list_res, self.sale.invoice_number)

    def test_debt_register_payment_requires_post(self):
        """Registrar abono debe rechazar peticiones GET con 405."""
        debt = CustomerDebt.objects.create(
            customer=self.customer,
            sale=self.sale,
            total_amount=Decimal('100.00'),
            paid_amount=Decimal('0.00'),
            pending_balance=Decimal('100.00'),
        )
        self.assertTrue(self.client.login(username='admin_debt', password='Password123!'))
        url = reverse('customers:debt_register_payment', kwargs={'pk': debt.pk})
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_customer_list_avoids_n_plus_one_queries(self):
        """El listado de clientes debe ejecutar un número constante de consultas sin N+1."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.assertTrue(self.client.login(username='admin_debt', password='Password123!'))
        url = reverse('customers:customer_list')

        def create_customer_with_sale_and_debt(idx):
            c = Customer.objects.create(name=f'Cliente N1 {idx}', phone=f'30000000{idx:02d}')
            s = Sale.objects.create(
                invoice_number=f'FAC-N1-{idx:03d}',
                customer=c,
                user=self.admin,
                payment_method=Sale.PAYMENT_CREDIT,
                subtotal=Decimal('120.00'),
                total=Decimal('120.00'),
            )
            CustomerDebt.objects.create(
                customer=c,
                sale=s,
                total_amount=Decimal('120.00'),
                paid_amount=Decimal('20.00'),
                pending_balance=Decimal('100.00'),
            )
            return c

        create_customer_with_sale_and_debt(1)
        with CaptureQueriesContext(connection) as ctx_small:
            res_small = self.client.get(url)
        self.assertEqual(res_small.status_code, 200)
        self.assertContains(res_small, '1 compras')
        self.assertContains(res_small, '$100,00')

        for i in range(2, 8):
            create_customer_with_sale_and_debt(i)
        with CaptureQueriesContext(connection) as ctx_large:
            res_large = self.client.get(url)
        self.assertEqual(res_large.status_code, 200)
        self.assertEqual(len(ctx_small.captured_queries), len(ctx_large.captured_queries))
