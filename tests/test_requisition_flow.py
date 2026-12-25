# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestRequisitionFlow(TransactionCase):
    """End to end checks of the requisition workflow and of the approval matrix."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.group_user = cls.env.ref('masar_purchase_approval.group_requisition_user')
        cls.group_approver = cls.env.ref('masar_purchase_approval.group_requisition_approver')
        cls.group_manager = cls.env.ref('masar_purchase_approval.group_requisition_manager')
        cls.requester = cls._create_user('masar_requester', cls.group_user)
        cls.approver = cls._create_user('masar_approver', cls.group_approver)
        cls.manager = cls._create_user('masar_manager', cls.group_manager)
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Cairo Office Supplies',
            'supplier_rank': 1,
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Laptop 14"',
            'standard_price': 500.0,
            'purchase_ok': True,
        })

    @classmethod
    def _create_user(cls, login, group):
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': login.replace('masar_', '').title(),
            'login': login,
            'email': '%s@example.com' % login,
            'group_ids': [(6, 0, [group.id, cls.env.ref('base.group_user').id])],
        })

    def _create_requisition(self, quantity=1.0, price=500.0, user=None):
        user = user or self.requester
        return self.env['masar.purchase.requisition'].with_user(user).create({
            'requester_id': user.id,
            'vendor_id': self.vendor.id,
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'name': 'Laptop',
                'product_qty': quantity,
                'price_unit': price,
            })],
        })

    # ------------------------------------------------------------------
    # Document basics
    # ------------------------------------------------------------------
    def test_sequence_and_total(self):
        requisition = self._create_requisition(quantity=3.0, price=500.0)
        self.assertTrue(requisition.name.startswith('REQ/'),
                        "A requisition must get a reference from the sequence")
        self.assertEqual(requisition.state, 'draft')
        self.assertAlmostEqual(requisition.amount_total, 1500.0)

    def test_required_date_cannot_precede_request_date(self):
        with self.assertRaises(Exception):
            self._create_requisition().write({'date_required': '2000-01-01'})

    # ------------------------------------------------------------------
    # Approval matrix
    # ------------------------------------------------------------------
    def test_single_level_below_threshold(self):
        requisition = self._create_requisition(quantity=1.0, price=500.0)
        requisition.with_user(self.requester).action_submit()
        self.assertEqual(requisition.state, 'submitted')
        self.assertEqual(len(requisition.approval_ids), 1,
                         "Below the management threshold only one level applies")
        self.assertEqual(requisition.current_group_id, self.group_approver)

        requisition.with_user(self.approver).action_approve(comment='Looks fine')
        self.assertEqual(requisition.state, 'approved')
        self.assertEqual(requisition.approval_ids.state, 'approved')

    def test_two_levels_above_threshold(self):
        requisition = self._create_requisition(quantity=40.0, price=500.0)
        self.assertAlmostEqual(requisition.amount_total, 20000.0)
        requisition.with_user(self.requester).action_submit()
        self.assertEqual(len(requisition.approval_ids), 2,
                         "Above the management threshold both levels apply")

        requisition.with_user(self.approver).action_approve()
        self.assertEqual(requisition.state, 'submitted',
                         "The document stays submitted while a level is pending")
        self.assertEqual(requisition.current_group_id, self.group_manager)

        requisition.with_user(self.manager).action_approve()
        self.assertEqual(requisition.state, 'approved')

    def test_requester_cannot_approve_own_requisition(self):
        requisition = self._create_requisition(user=self.approver)
        requisition.with_user(self.approver).action_submit()
        with self.assertRaises(UserError):
            requisition.with_user(self.approver).action_approve()

    def test_rejection_and_reset(self):
        requisition = self._create_requisition()
        requisition.with_user(self.requester).action_submit()
        requisition.with_user(self.approver).action_reject(comment='Buy last quarter instead')
        self.assertEqual(requisition.state, 'rejected')
        self.assertEqual(requisition.rejection_reason, 'Buy last quarter instead')

        requisition.with_user(self.requester).action_reset_draft()
        self.assertEqual(requisition.state, 'draft')

    def test_submit_without_rule_raises(self):
        self.env['masar.approval.rule'].search([]).write({'active': False})
        requisition = self._create_requisition()
        with self.assertRaises(UserError):
            requisition.with_user(self.requester).action_submit()

    def test_cannot_edit_once_submitted(self):
        requisition = self._create_requisition()
        requisition.with_user(self.requester).action_submit()
        with self.assertRaises(UserError):
            requisition.with_user(self.requester).write({'justification': 'too late'})

    # ------------------------------------------------------------------
    # Conversion
    # ------------------------------------------------------------------
    def test_create_rfq_from_approved_requisition(self):
        requisition = self._create_requisition(quantity=2.0, price=500.0)
        requisition.with_user(self.requester).action_submit()
        requisition.with_user(self.approver).action_approve()
        self.assertEqual(requisition.state, 'approved')

        requisition.with_user(self.requester).action_create_rfq()
        self.assertEqual(requisition.state, 'rfq')
        order = requisition.purchase_order_id
        self.assertTrue(order.exists(), "A request for quotation must be created")
        self.assertEqual(order.partner_id, self.vendor)
        self.assertEqual(len(order.order_line), 1)
        self.assertAlmostEqual(order.order_line.product_qty, 2.0)

    def test_rfq_requires_approved_state(self):
        requisition = self._create_requisition()
        with self.assertRaises(UserError):
            requisition.with_user(self.requester).action_create_rfq()
