# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError


class MasarApprovalActionWizard(models.TransientModel):
    """Collects the decision and the comment of an approver."""

    _name = 'masar.approval.action.wizard'
    _description = 'Approve or Reject a Purchase Requisition'

    requisition_id = fields.Many2one(
        'masar.purchase.requisition', string='Requisition',
        required=True, ondelete='cascade')
    action = fields.Selection(
        selection=[('approve', 'Approve'), ('reject', 'Reject')],
        string='Decision', required=True, default='approve')
    comment = fields.Text(
        string='Comment',
        help="Optional when approving, required when rejecting.")

    def action_confirm(self):
        self.ensure_one()
        if self.action == 'reject':
            if not self.comment:
                raise UserError(_("Please give a reason for the rejection."))
            self.requisition_id.action_reject(comment=self.comment)
        else:
            self.requisition_id.action_approve(comment=self.comment)
        return {'type': 'ir.actions.act_window_close'}
