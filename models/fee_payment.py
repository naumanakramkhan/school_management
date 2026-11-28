# -*- coding: utf-8 -*-
from odoo import models, fields, api

class SchoolFeePayment(models.Model):
    _name = 'school.fee.payment'
    _description = 'School Fee Payment'

    student_id = fields.Many2one('res.partner', string='Student', required=True)
    admission_fee = fields.Float(string='Admission Fee', default=0.0)
    tuition_fee = fields.Float(string='Tuition Fee', default=0.0)
    total_amount = fields.Float(string='Total Amount', compute='_compute_total', store=True)
    journal_id = fields.Many2one('account.journal', string='Journal', domain=[('type', 'in', ['bank', 'cash'])], required=True)
    move_id = fields.Many2one('account.move', string='Journal Entry', readonly=True)

    @api.depends('admission_fee', 'tuition_fee')
    def _compute_total(self):
        for rec in self:
            rec.total_amount = rec.admission_fee + rec.tuition_fee

    def action_post_fee(self):
        """Automatically create a balanced customer invoice and register payment."""
        for rec in self:
            # 1. Create the Invoice/Journal Entry programmatically
            move_vals = {
                'move_type': 'out_invoice',
                'partner_id': rec.student_id.id,
                'invoice_date': fields.Date.context_today(rec),
                'journal_id': self.env['account.journal'].search([('type', '=', 'sale')], limit=1).id,
                'invoice_line_ids': []
            }

            if rec.admission_fee > 0:
                move_vals['invoice_line_ids'].append((0, 0, {
                    'name': 'Admission Fee',
                    'quantity': 1,
                    'price_unit': rec.admission_fee,
                }))
            if rec.tuition_fee > 0:
                move_vals['invoice_line_ids'].append((0, 0, {
                    'name': 'Tuition Fee',
                    'quantity': 1,
                    'price_unit': rec.tuition_fee,
                }))

            invoice = self.env['account.move'].create(move_vals)
            invoice.action_post()
            rec.move_id = invoice.id

            # 2. Register Payment automatically to clear the invoice instantly
            payment_register = self.env['account.payment.register'].with_context(
                active_model='account.move',
                active_ids=invoice.ids,
            ).create({
                'journal_id': rec.journal_id.id,
                'amount': rec.total_amount,
                'payment_date': fields.Date.context_today(rec),
            })
            payment_register.action_create_payments()

        return True