# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MasarApprovalRule(models.Model):
    """One level of the approval matrix.

    A rule applies to a requisition when its estimated total falls inside the
    rule's amount range. Every rule that applies becomes one approval step, in
    ``sequence`` order: the lowest sequence is the first approver.
    """

    _name = 'masar.approval.rule'
    _description = 'Purchase Requisition Approval Rule'
    _order = 'sequence, min_amount, id'

    name = fields.Char(string='Description', required=True, translate=True)
    sequence = fields.Integer(
        string='Level Order', default=10,
        help="Rules are applied in this order. The lowest number is the first approval level.")
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', string='Currency', readonly=True)
    min_amount = fields.Monetary(
        string='Minimum Amount', currency_field='currency_id', default=0.0,
        help="The rule applies when the requisition total is greater than or equal to this amount.")
    max_amount = fields.Monetary(
        string='Maximum Amount', currency_field='currency_id', default=0.0,
        help="The rule applies when the requisition total is lower than or equal to this amount. "
             "Leave at zero for no upper limit.")
    group_id = fields.Many2one(
        'res.groups', string='Approver Group', required=True, ondelete='restrict',
        help="Users of this group can approve the requisition at this level.")
    allow_self_approval = fields.Boolean(
        string='Allow Self Approval',
        help="If checked, the requester may also approve their own requisition at this level. "
             "Leave unchecked to keep requester and approver separated.")
    approval_count = fields.Integer(
        string='Approval Steps', compute='_compute_approval_count')

    @api.depends('name')
    def _compute_approval_count(self):
        Approval = self.env['masar.purchase.approval']
        for rule in self:
            rule.approval_count = Approval.search_count([('rule_id', '=', rule.id)])

    @api.constrains('min_amount', 'max_amount')
    def _check_amount_range(self):
        for rule in self:
            if rule.max_amount and rule.max_amount < rule.min_amount:
                raise ValidationError(_(
                    "Rule %(rule)s: the maximum amount cannot be lower than the minimum amount.",
                    rule=rule.name))

    @api.model
    def _get_rules_for_amount(self, amount, company):
        """Return the rules that apply to ``amount``, ordered by approval level."""
        rules = self.search([('company_id', '=', company.id)])
        matching = rules.filtered(
            lambda rule: amount >= rule.min_amount
            and (not rule.max_amount or amount <= rule.max_amount))
        return matching.sorted(key=lambda rule: (rule.sequence, rule.min_amount, rule.id))
