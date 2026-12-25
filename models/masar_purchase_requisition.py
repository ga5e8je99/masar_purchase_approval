# -*- coding: utf-8 -*-
from datetime import datetime, time

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

#: Fields that stop being editable once the requisition leaves the draft stage.
LOCKED_FIELDS = ('line_ids', 'vendor_id', 'date_requested', 'date_required', 'justification')


class MasarPurchaseRequisition(models.Model):
    _name = 'masar.purchase.requisition'
    _description = 'Purchase Requisition'
    _inherit = ['mail.thread']
    _order = 'name desc, id desc'
    _rec_name = 'name'

    # ------------------------------------------------------------------
    # Fields
    # ------------------------------------------------------------------
    name = fields.Char(
        string='Reference', default=lambda self: _('New'),
        copy=False, readonly=True, index=True)
    state = fields.Selection(
        selection=[
            ('draft', 'Draft'),
            ('submitted', 'Waiting Approval'),
            ('approved', 'Approved'),
            ('rejected', 'Rejected'),
            ('cancelled', 'Cancelled'),
            ('rfq', 'RFQ Created'),
        ],
        string='Status', default='draft', required=True,
        copy=False, tracking=True, index=True)
    requester_id = fields.Many2one(
        'res.users', string='Requested By', required=True, index=True,
        default=lambda self: self.env.user, tracking=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        related='company_id.currency_id', string='Currency', readonly=True)
    vendor_id = fields.Many2one(
        'res.partner', string='Suggested Vendor', check_company=True,
        domain=[('supplier_rank', '>', 0)],
        help="Vendor suggested by the requester. Used when the approved "
             "requisition is converted into a request for quotation.")
    date_requested = fields.Date(
        string='Request Date', required=True,
        default=fields.Date.context_today, tracking=True)
    date_required = fields.Date(string='Required By', tracking=True)
    justification = fields.Text(string='Justification')
    line_ids = fields.One2many(
        'masar.purchase.requisition.line', 'requisition_id',
        string='Lines', copy=True)
    approval_ids = fields.One2many(
        'masar.purchase.approval', 'requisition_id',
        string='Approval Steps', copy=False, readonly=True)
    amount_total = fields.Monetary(
        string='Estimated Total', compute='_compute_amount_total',
        store=True, currency_field='currency_id')
    current_approval_id = fields.Many2one(
        'masar.purchase.approval', string='Current Approval Step',
        compute='_compute_current_approval')
    current_group_id = fields.Many2one(
        'res.groups', string='Waiting For',
        compute='_compute_current_approval')
    can_approve = fields.Boolean(
        string='Can Approve', compute='_compute_can_approve')
    is_approver = fields.Boolean(
        string='Is Approver', compute='_compute_can_approve')
    approval_progress = fields.Char(
        string='Approval Progress', compute='_compute_approval_progress')
    pending_approval_count = fields.Integer(
        string='Pending Steps', compute='_compute_approval_progress')
    rejection_reason = fields.Text(
        string='Rejection Reason', copy=False, readonly=True, tracking=True)
    purchase_order_id = fields.Many2one(
        'purchase.order', string='Request for Quotation',
        copy=False, readonly=True)
    approver_partner_ids = fields.Many2many(
        'res.partner', string='Current Approvers',
        compute='_compute_approver_partner_ids')
    approver_partner_csv = fields.Char(
        string='Current Approver Ids',
        compute='_compute_approver_partner_ids',
        help="Comma separated partner ids of the approvers of the current level, "
             "used by the mail template recipient field.")

    # ------------------------------------------------------------------
    # Compute
    # ------------------------------------------------------------------
    @api.depends('line_ids.subtotal')
    def _compute_amount_total(self):
        for requisition in self:
            requisition.amount_total = sum(requisition.line_ids.mapped('subtotal'))

    @api.depends('approval_ids.state', 'approval_ids.sequence', 'approval_ids.group_id')
    def _compute_current_approval(self):
        for requisition in self:
            pending = requisition.approval_ids.filtered(
                lambda approval: approval.state == 'pending')
            current = pending.sorted(key=lambda approval: (approval.sequence, approval.id))[:1]
            requisition.current_approval_id = current
            requisition.current_group_id = current.group_id

    @api.depends('current_approval_id', 'state', 'requester_id')
    def _compute_can_approve(self):
        user = self.env.user
        user_groups = user.all_group_ids
        for requisition in self:
            approval = requisition.current_approval_id
            in_group = bool(approval and approval.group_id & user_groups)
            requisition.is_approver = in_group
            can_approve = in_group and requisition.state == 'submitted'
            if can_approve and requisition.requester_id == user and not approval.allow_self_approval:
                can_approve = False
            requisition.can_approve = can_approve

    @api.depends('approval_ids.state')
    def _compute_approval_progress(self):
        for requisition in self:
            steps = requisition.approval_ids
            done = len(steps.filtered(lambda approval: approval.state == 'approved'))
            requisition.approval_progress = "%s/%s" % (done, len(steps)) if steps else ""
            requisition.pending_approval_count = len(
                steps.filtered(lambda approval: approval.state == 'pending'))

    @api.depends('current_approval_id')
    def _compute_approver_partner_ids(self):
        for requisition in self:
            group = requisition.current_approval_id.group_id
            if not group:
                requisition.approver_partner_ids = self.env['res.partner']
                requisition.approver_partner_csv = False
                continue
            users = self.env['res.users'].sudo().search(
                [('all_group_ids', 'in', group.ids)])
            requisition.approver_partner_ids = users.partner_id
            requisition.approver_partner_csv = ','.join(
                str(partner_id) for partner_id in users.partner_id.ids)

    # ------------------------------------------------------------------
    # Constraints and CRUD
    # ------------------------------------------------------------------
    @api.constrains('date_requested', 'date_required')
    def _check_dates(self):
        for requisition in self:
            if requisition.date_required and requisition.date_requested \
                    and requisition.date_required < requisition.date_requested:
                raise ValidationError(_(
                    "The required date cannot be earlier than the request date."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'masar.purchase.requisition') or _('New')
        return super().create(vals_list)

    def write(self, vals):
        if set(vals) & set(LOCKED_FIELDS):
            locked = self.filtered(
                lambda requisition: requisition.state not in ('draft', 'rejected'))
            if locked:
                raise UserError(_(
                    "%(name)s is already submitted for approval and can no longer be "
                    "modified. Reset it to draft first.",
                    name=locked[0].name))
        return super().write(vals)

    def unlink(self):
        locked = self.filtered(
            lambda requisition: requisition.state not in ('draft', 'cancelled'))
        if locked:
            raise UserError(_(
                "%(name)s cannot be deleted once submitted. Cancel it instead.",
                name=locked[0].name))
        return super().unlink()

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_submit(self):
        """Build the approval steps from the approval matrix and submit."""
        for requisition in self:
            if requisition.state not in ('draft', 'rejected'):
                raise UserError(_(
                    "Only a draft or a rejected requisition can be submitted for approval."))
            if not requisition.line_ids:
                raise UserError(_("Add at least one line before submitting the requisition."))
            if requisition.amount_total <= 0:
                raise UserError(_("The estimated total must be greater than zero."))
            rules = self.env['masar.approval.rule']._get_rules_for_amount(
                requisition.amount_total, requisition.company_id)
            if not rules:
                raise UserError(_(
                    "No approval rule covers an amount of %(amount)s. "
                    "Configure the approval matrix under Requisitions > Configuration.",
                    amount=requisition.amount_total))
            # The steps are workflow data owned by the system: a requester is not
            # given write access to the approval log, so the engine writes it.
            requisition.approval_ids.sudo().unlink()
            for rule in rules:
                self.env['masar.purchase.approval'].sudo().create({
                    'requisition_id': requisition.id,
                    'rule_id': rule.id,
                    'sequence': rule.sequence,
                })
            requisition.write({'state': 'submitted', 'rejection_reason': False})
            requisition.invalidate_recordset()
            requisition._notify_current_approvers()
        return True

    def action_approve(self, comment=None):
        for requisition in self:
            approval = requisition.current_approval_id
            if requisition.state != 'submitted' or not approval:
                raise UserError(_("This requisition is not waiting for approval."))
            if not requisition.can_approve:
                raise UserError(_(
                    "You are not allowed to approve this requisition at this step."))
            approval.write({
                'state': 'approved',
                'user_id': self.env.user.id,
                'date_action': fields.Datetime.now(),
                'comment': comment or False,
            })
            requisition.invalidate_recordset()
            requisition.message_post(
                body=Markup("<p>%s</p>") % _(
                    "Approved at level %(level)s by %(user)s.",
                    level=approval.sequence, user=self.env.user.name),
                subtype_xmlid='mail.mt_note')
            if requisition.approval_ids.filtered(lambda step: step.state == 'pending'):
                requisition._notify_current_approvers()
            else:
                requisition.write({'state': 'approved'})
                requisition._notify_requester(
                    'masar_purchase_approval.mail_template_requisition_approved')
        return True

    def action_reject(self, comment=None):
        for requisition in self:
            approval = requisition.current_approval_id
            if requisition.state != 'submitted' or not approval:
                raise UserError(_("This requisition is not waiting for approval."))
            if not requisition.can_approve:
                raise UserError(_(
                    "You are not allowed to reject this requisition at this step."))
            if not comment:
                raise UserError(_("Please give a reason for the rejection."))
            approval.write({
                'state': 'rejected',
                'user_id': self.env.user.id,
                'date_action': fields.Datetime.now(),
                'comment': comment,
            })
            requisition.invalidate_recordset()
            requisition.write({'state': 'rejected', 'rejection_reason': comment})
            requisition._notify_requester(
                'masar_purchase_approval.mail_template_requisition_rejected')
        return True

    def action_cancel(self):
        for requisition in self:
            if requisition.state == 'rfq':
                raise UserError(_(
                    "This requisition is already linked to a request for quotation."))
            requisition.write({'state': 'cancelled'})
        return True

    def action_reset_draft(self):
        is_manager = self.env.user.has_group(
            'masar_purchase_approval.group_requisition_manager')
        for requisition in self:
            if requisition.state not in ('rejected', 'cancelled'):
                raise UserError(_(
                    "Only a rejected or cancelled requisition can be reset to draft."))
            if not is_manager and requisition.requester_id != self.env.user:
                raise UserError(_(
                    "Only the requester or a requisition manager can reset this document."))
            requisition.write({'state': 'draft', 'rejection_reason': False})
        return True

    def action_create_rfq(self):
        """Convert an approved requisition into a draft request for quotation."""
        self.ensure_one()
        if self.state != 'approved':
            raise UserError(_(
                "Only an approved requisition can be converted into a request for quotation."))
        if self.purchase_order_id:
            raise UserError(_(
                "This requisition is already linked to %(name)s.",
                name=self.purchase_order_id.name))
        if not self.vendor_id:
            raise UserError(_(
                "Set a suggested vendor before creating the request for quotation."))
        if not self.line_ids:
            raise UserError(_("Add at least one line before creating the request for quotation."))

        date_planned = datetime.combine(self.date_required, time(12, 0)) \
            if self.date_required else fields.Datetime.now()
        order_lines = []
        for line in self.line_ids:
            values = {
                'product_id': line.product_id.id,
                'product_qty': line.product_qty,
                'uom_id': line.product_uom_id.id,
                'price_unit': line.price_unit,
                'date_planned': date_planned,
                'tax_ids': [(6, 0, [])],
            }
            # The purchase line computes its own description from the product.
            # Only keep the requisition wording when it adds something.
            if not line.product_id or line.name != line.product_id.display_name:
                values['name'] = line.name
            order_lines.append((0, 0, values))
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor_id.id,
            'origin': self.name,
            'company_id': self.company_id.id,
            'date_order': fields.Datetime.now(),
            'order_line': order_lines,
        })
        self.write({'purchase_order_id': order.id, 'state': 'rfq'})
        self.message_post(
            body=Markup("<p>%s</p>") % _(
                "Request for quotation %(name)s created from this requisition.",
                name=order.name),
            subtype_xmlid='mail.mt_note')
        return {
            'type': 'ir.actions.act_window',
            'name': _('Request for Quotation'),
            'res_model': 'purchase.order',
            'res_id': order.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_view_purchase_order(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Request for Quotation'),
            'res_model': 'purchase.order',
            'res_id': self.purchase_order_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    # ------------------------------------------------------------------
    # Wizards
    # ------------------------------------------------------------------
    def _open_decision_wizard(self, decision):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Approve Requisition') if decision == 'approve' else _('Reject Requisition'),
            'res_model': 'masar.approval.action.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_requisition_id': self.id,
                'default_action': decision,
            },
        }

    def action_open_approve_wizard(self):
        return self._open_decision_wizard('approve')

    def action_open_reject_wizard(self):
        return self._open_decision_wizard('reject')

    # ------------------------------------------------------------------
    # Mail
    # ------------------------------------------------------------------
    def _notify_current_approvers(self):
        self.ensure_one()
        partners = self.approver_partner_ids
        if not partners:
            return
        group_name = self.current_approval_id.group_id.display_name or _("an approver")
        self.message_post(
            body=Markup("<p>%s</p>") % _(
                "Requisition %(name)s submitted by %(requester)s is waiting for approval "
                "at level %(level)s (%(group)s).",
                name=self.name,
                requester=self.requester_id.name,
                level=self.current_approval_id.sequence,
                group=group_name),
            partner_ids=partners.ids,
            subtype_xmlid='mail.mt_comment')
        template = self.env.ref(
            'masar_purchase_approval.mail_template_requisition_submitted',
            raise_if_not_found=False)
        if template:
            template.send_mail(self.id, force_send=False)

    def _notify_requester(self, template_xmlid):
        self.ensure_one()
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        if template:
            template.send_mail(self.id, force_send=False)
