# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError


# ==========================================
# EXPENSE TYPES / CATEGORIES
# ==========================================
class SchoolExpenseType(models.Model):
    _name = 'school.expense.type'
    _description = 'School Expense Type'

    name = fields.Char(string='Expense Category Name', required=True)
    account_id = fields.Many2one(
        'account.account',
        string='Expense Account',
        domain="[('account_type', 'in', ('expense', 'expense_depreciation', 'expense_direct_cost'))]",
        help="Account where expense postings will land."
    )
    journal_id = fields.Many2one(
        'account.journal',
        string='Default Journal',
        domain="[('type', '=', 'purchase')]",
        help="Default purchase/vendor journal for this expense type."
    )
    description = fields.Text(string='Description')


# ==========================================
# STUDENT FEE MANAGEMENT (Partial Payments & Journals)
# ==========================================
class StudentFee(models.Model):
    _name = 'student.fee'
    _description = 'Student Fee Management'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Fee Reference', required=True, copy=False, readonly=True,
                       default=lambda self: _('New'))
    student_id = fields.Many2one('res.partner', string='Student', required=True, tracking=True,
                                 domain=[('is_student', '=', True)])
    fee_type_id = fields.Many2one('student.fee.type', string='Fee Type', required=True, tracking=True)
    amount = fields.Monetary(string='Total Fee Amount', required=True, tracking=True)
    currency_id = fields.Many2one('res.currency', string='Currency',
                                  default=lambda self: self.env.company.currency_id)
    company_id = fields.Many2one('res.company', string='Company', required=True,
                                 default=lambda self: self.env.company)
    date = fields.Date(string='Fee Date', default=fields.Date.context_today, required=True)
    due_date = fields.Date(string='Due Date')
    note = fields.Text(string='Notes')

    journal_id = fields.Many2one(
        'account.journal', string='Journal',
        domain="[('type', '=', 'sale'), ('company_id', '=', company_id)]",
        help="Sales journal used for creating student fee invoices."
    )

    state = fields.Selection([
        ('draft', 'Draft'),
        ('invoiced', 'Invoiced'),
        ('cancel', 'Cancelled'),
    ], string='Status', default='draft', tracking=True)

    move_id = fields.Many2one('account.move', string='Customer Invoice', readonly=True, copy=False)
    payment_state = fields.Selection(related='move_id.payment_state', string='Payment Status', store=True)
    amount_paid = fields.Monetary(string='Amount Paid', compute='_compute_payment_totals', store=True)
    amount_due = fields.Monetary(string='Balance Due', compute='_compute_payment_totals', store=True)

    @api.depends('move_id.amount_residual', 'move_id.payment_state', 'amount')
    def _compute_payment_totals(self):
        for rec in self:
            if rec.move_id:
                rec.amount_due = rec.move_id.amount_residual
                rec.amount_paid = rec.amount - rec.amount_due
            else:
                rec.amount_due = rec.amount
                rec.amount_paid = 0.0

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('student.fee') or _('New')
        return super().create(vals_list)

    def _prepare_invoice_vals(self):
        self.ensure_one()
        fee_type = self.fee_type_id
        line = {
            'product_id': fee_type.product_id.id if fee_type.product_id else False,
            'name': "%s - %s (%s)" % (fee_type.name, self.student_id.name, self.name),
            'quantity': 1,
            'price_unit': self.amount,
        }
        if fee_type.account_id:
            line['account_id'] = fee_type.account_id.id

        vals = {
            'move_type': 'out_invoice',
            'partner_id': self.student_id.id,
            'invoice_date': self.date,
            'ref': self.name,
            'invoice_origin': self.name,
            'currency_id': self.currency_id.id,
            'company_id': self.company_id.id,
            'invoice_line_ids': [(0, 0, line)],
        }
        if self.journal_id:
            vals['journal_id'] = self.journal_id.id
        if self.due_date:
            vals['invoice_date_due'] = self.due_date
        return vals

    def action_create_invoice(self):
        for rec in self:
            if rec.move_id:
                raise UserError(_("An invoice has already been created for this fee record."))
            invoice = self.env['account.move'].with_company(rec.company_id).create(rec._prepare_invoice_vals())
            invoice.action_post()
            rec.write({'move_id': invoice.id, 'state': 'invoiced'})
        return True

    def action_register_payment(self):
        self.ensure_one()
        if not self.move_id:
            raise UserError(_("Please generate an invoice before registering a payment."))
        return self.move_id.action_register_payment()


# ==========================================
# STAFF & TEACHER SALARIES
# ==========================================
class StaffSalary(models.Model):
    _name = 'staff.salary'
    _description = 'Staff & Teacher Salary'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Salary Ref', required=True, copy=False, readonly=True, default=lambda self: _('New'))
    employee_id = fields.Many2one('res.partner', string='Staff / Teacher', required=True, tracking=True,
                                  domain=[('is_teacher', '=', True)])
    month_year = fields.Char(string='For Month (e.g. Oct 2026)', required=True)
    amount = fields.Monetary(string='Gross Salary Amount', required=True, tracking=True)
    currency_id = fields.Many2one('res.currency', string='Currency', default=lambda self: self.env.company.currency_id)
    company_id = fields.Many2one('res.company', string='Company', required=True, default=lambda self: self.env.company)
    date = fields.Date(string='Issue Date', default=fields.Date.context_today, required=True)
    note = fields.Text(string='Notes')

    account_id = fields.Many2one(
        'account.account', string='Salary Account',
        domain="[('account_type', 'in', ('expense', 'expense_direct_cost'))]"
    )
    journal_id = fields.Many2one(
        'account.journal', string='Journal',
        domain="[('type', '=', 'purchase'), ('company_id', '=', company_id)]"
    )

    state = fields.Selection([
        ('draft', 'Draft'),
        ('approved', 'Approved'),
        ('paid', 'Paid'),
        ('cancel', 'Cancelled'),
    ], string='Status', default='draft', tracking=True)

    move_id = fields.Many2one('account.move', string='Vendor Bill', readonly=True, copy=False)
    payment_state = fields.Selection(related='move_id.payment_state', string='Payment Status', store=True)
    amount_paid = fields.Monetary(string='Amount Paid', compute='_compute_payment_totals', store=True)
    amount_due = fields.Monetary(string='Remaining Balance', compute='_compute_payment_totals', store=True)

    @api.depends('move_id.amount_residual', 'move_id.payment_state', 'amount')
    def _compute_payment_totals(self):
        for rec in self:
            if rec.move_id:
                rec.amount_due = rec.move_id.amount_residual
                rec.amount_paid = rec.amount - rec.amount_due
            else:
                rec.amount_due = rec.amount
                rec.amount_paid = 0.0

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('staff.salary') or _('New')
        return super().create(vals_list)

    def action_approve(self):
        for rec in self:
            line = {
                'name': f"Salary Payment for {rec.month_year}",
                'quantity': 1,
                'price_unit': rec.amount,
            }
            if rec.account_id:
                line['account_id'] = rec.account_id.id

            bill_vals = {
                'move_type': 'in_invoice',
                'partner_id': rec.employee_id.id,
                'invoice_date': rec.date,
                'ref': f"Salary {rec.month_year} - {rec.name}",
                'currency_id': rec.currency_id.id,
                'company_id': rec.company_id.id,
                'invoice_line_ids': [(0, 0, line)],
            }
            if rec.journal_id:
                bill_vals['journal_id'] = rec.journal_id.id

            bill = self.env['account.move'].with_company(rec.company_id).create(bill_vals)
            bill.action_post()
            rec.write({'move_id': bill.id, 'state': 'approved'})

    def action_register_payment(self):
        self.ensure_one()
        if not self.move_id:
            raise UserError(_("Please approve the salary record first."))
        return self.move_id.action_register_payment()


# ==========================================
# SCHOOL EXPENSES
# ==========================================
class SchoolExpense(models.Model):
    _name = 'school.expense'
    _description = 'School General Expenses'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Expense Title', required=True)
    expense_type_id = fields.Many2one('school.expense.type', string='Expense Category', required=True)
    vendor_id = fields.Many2one('res.partner', string='Vendor / Payee')
    amount = fields.Monetary(string='Amount', required=True)
    currency_id = fields.Many2one('res.currency', string='Currency', default=lambda self: self.env.company.currency_id)
    company_id = fields.Many2one('res.company', string='Company', required=True, default=lambda self: self.env.company)
    date = fields.Date(string='Expense Date', default=fields.Date.context_today, required=True)
    note = fields.Text(string='Description / Notes')

    account_id = fields.Many2one(
        'account.account', string='Expense Account',
        domain="[('account_type', 'in', ('expense', 'expense_depreciation', 'expense_direct_cost'))]"
    )
    journal_id = fields.Many2one(
        'account.journal', string='Journal',
        domain="[('type', '=', 'purchase'), ('company_id', '=', company_id)]"
    )

    state = fields.Selection([
        ('draft', 'Draft'),
        ('posted', 'Posted'),
        ('cancel', 'Cancelled'),
    ], string='Status', default='draft', tracking=True)

    move_id = fields.Many2one('account.move', string='Accounting Bill', readonly=True, copy=False)
    payment_state = fields.Selection(related='move_id.payment_state', string='Payment Status', store=True)
    amount_paid = fields.Monetary(string='Paid', compute='_compute_payment_totals', store=True)
    amount_due = fields.Monetary(string='Unpaid', compute='_compute_payment_totals', store=True)

    @api.onchange('expense_type_id')
    def _onchange_expense_type_id(self):
        if self.expense_type_id:
            if self.expense_type_id.account_id:
                self.account_id = self.expense_type_id.account_id
            if self.expense_type_id.journal_id:
                self.journal_id = self.expense_type_id.journal_id

    @api.depends('move_id.amount_residual', 'move_id.payment_state', 'amount')
    def _compute_payment_totals(self):
        for rec in self:
            if rec.move_id:
                rec.amount_due = rec.move_id.amount_residual
                rec.amount_paid = rec.amount - rec.amount_due
            else:
                rec.amount_due = rec.amount
                rec.amount_paid = 0.0

    def action_post_expense(self):
        for rec in self:
            line = {
                'name': rec.name,
                'quantity': 1,
                'price_unit': rec.amount,
            }
            account = rec.account_id or rec.expense_type_id.account_id
            if account:
                line['account_id'] = account.id

            bill_vals = {
                'move_type': 'in_invoice',
                'partner_id': rec.vendor_id.id if rec.vendor_id else self.env.company.partner_id.id,
                'invoice_date': rec.date,
                'ref': rec.name,
                'currency_id': rec.currency_id.id,
                'company_id': rec.company_id.id,
                'invoice_line_ids': [(0, 0, line)],
            }
            journal = rec.journal_id or rec.expense_type_id.journal_id
            if journal:
                bill_vals['journal_id'] = journal.id

            bill = self.env['account.move'].with_company(rec.company_id).create(bill_vals)
            bill.action_post()
            rec.write({'move_id': bill.id, 'state': 'posted'})

    def action_register_payment(self):
        self.ensure_one()
        if not self.move_id:
            raise UserError(_("Please post the expense before registering a payment."))
        return self.move_id.action_register_payment()