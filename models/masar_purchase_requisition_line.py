# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MasarPurchaseRequisitionLine(models.Model):
    _name = 'masar.purchase.requisition.line'
    _description = 'Purchase Requisition Line'
    _order = 'requisition_id, sequence, id'

    requisition_id = fields.Many2one(
        'masar.purchase.requisition', string='Requisition',
        required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one(
        'product.product', string='Product',
        domain=[('purchase_ok', '=', True)], ondelete='restrict')
    name = fields.Char(string='Description', required=True)
    product_qty = fields.Float(
        string='Quantity', default=1.0, required=True, digits='Product Unit')
    product_uom_id = fields.Many2one('uom.uom', string='Unit of Measure')
    price_unit = fields.Float(
        string='Estimated Unit Price', digits='Product Price')
    subtotal = fields.Monetary(
        string='Subtotal', compute='_compute_subtotal', store=True,
        currency_field='currency_id')
    currency_id = fields.Many2one(
        related='requisition_id.currency_id', string='Currency',
        store=True, readonly=True)
    company_id = fields.Many2one(
        related='requisition_id.company_id', string='Company',
        store=True, readonly=True)

    @api.depends('product_qty', 'price_unit')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.product_qty * line.price_unit

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for line in self:
            product = line.product_id
            if not product:
                continue
            if not line.name:
                line.name = product.display_name
            if not line.product_uom_id:
                line.product_uom_id = product.uom_id
            if not line.price_unit:
                line.price_unit = product.standard_price

    @api.constrains('product_qty')
    def _check_product_qty(self):
        for line in self:
            if line.product_qty <= 0:
                raise ValidationError(_("The quantity must be greater than zero."))

    @api.constrains('price_unit')
    def _check_price_unit(self):
        for line in self:
            if line.price_unit < 0:
                raise ValidationError(_("The estimated unit price cannot be negative."))
