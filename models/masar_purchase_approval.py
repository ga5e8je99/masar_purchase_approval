# -*- coding: utf-8 -*-
from odoo import fields, models


class MasarPurchaseApproval(models.Model):
    """One approval step of one requisition.

    Steps are created when the requisition is submitted and keep a snapshot of
    the rule they came from, so a later change to the approval matrix does not
    rewrite the history of a document already in flight.
    """

    _name = 'masar.purchase.approval'
    _description = 'Purchase Requisition Approval Step'
    _order = 'requisition_id, sequence, id'

    requisition_id = fields.Many2one(
        'masar.purchase.requisition', string='Requisition',
        required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(string='Level', default=10)
    rule_id = fields.Many2one(
        'masar.approval.rule', string='Approval Rule',
        required=True, ondelete='restrict', index=True)
    group_id = fields.Many2one(
        related='rule_id.group_id', string='Approver Group', store=True, readonly=True)
    allow_self_approval = fields.Boolean(
        related='rule_id.allow_self_approval', string='Allow Self Approval', readonly=True)
    state = fields.Selection(
        selection=[
            ('pending', 'Pending'),
            ('approved', 'Approved'),
            ('rejected', 'Rejected'),
        ],
        string='Status', default='pending', required=True, index=True)
    user_id = fields.Many2one('res.users', string='Approved By', readonly=True)
    date_action = fields.Datetime(string='Decision Date', readonly=True)
    comment = fields.Text(string='Comment', readonly=True)
    company_id = fields.Many2one(
        related='requisition_id.company_id', string='Company', store=True, readonly=True)
