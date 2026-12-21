from odoo import Command, api, fields, models
from odoo.exceptions import UserError, ValidationError


class DairyMilkDispatch(models.Model):
    _name = 'dairy.milk.dispatch'
    _description = "Bulk Milk Dispatch"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string="Reference", required=True, readonly=True, copy=False, default='/')
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True, index=True)
    session = fields.Selection(
        [('morning', "Morning"), ('evening', "Evening"), ('day', "Full Day")], required=True, default='day')
    partner_id = fields.Many2one(
        'res.partner', string="Customer", required=True, ondelete='restrict', tracking=True, check_company=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    state = fields.Selection([
        ('draft', "Draft"),
        ('confirmed', "Dispatched"),
        ('billed', "Billed"),
        ('cancelled', "Cancelled"),
    ], required=True, default='draft', tracking=True, copy=False)

    litres = fields.Float(string="Litres Dispatched", required=True, digits=(10, 2), tracking=True)
    fat = fields.Float(string="Avg Fat %", digits=(5, 2))
    snf = fields.Float(string="Avg SNF %", digits=(5, 2))
    vehicle = fields.Char(string="Vehicle / Can No.")
    rate_chart_id = fields.Many2one(
        'dairy.rate.chart', string="Rate Chart", compute='_compute_rate_chart_id', store=True, readonly=False,
        ondelete='set null', check_company=True)
    rate = fields.Monetary(
        string="Rate per Litre", compute='_compute_rate', store=True, readonly=False, tracking=True,
        help="Suggested from the rate chart. You can change it.")

    received_litres = fields.Float(string="Litres Received by Customer", digits=(10, 2), tracking=True)
    rejected_litres = fields.Float(string="Litres Rejected", digits=(10, 2), tracking=True)
    rejection_reason = fields.Char()
    shortage_litres = fields.Float(compute='_compute_quantities', store=True, digits=(10, 2))
    billable_litres = fields.Float(compute='_compute_quantities', store=True, digits=(10, 2))
    amount = fields.Monetary(compute='_compute_quantities', store=True)

    sellable_available = fields.Float(
        string="Sellable Milk Recorded", compute='_compute_over_dispatch', digits=(10, 2),
        help="Sellable litres recorded in Milk Entry for this date and session.")
    dispatched_total = fields.Float(
        string="Total Dispatched", compute='_compute_over_dispatch', digits=(10, 2),
        help="All dispatches for this date and session, this one included.")
    over_dispatch = fields.Boolean(compute='_compute_over_dispatch')

    sale_order_id = fields.Many2one('sale.order', string="Sales Order", readonly=True, copy=False, check_company=True)
    invoice_id = fields.Many2one('account.move', string="Invoice", readonly=True, copy=False, check_company=True)
    note = fields.Text(string="Notes")

    _litres_positive = models.Constraint('CHECK(litres > 0)', "Litres dispatched must be more than zero.")
    _received_positive = models.Constraint(
        'CHECK(received_litres >= 0 AND rejected_litres >= 0)', "Quantities cannot be negative.")
    _rate_positive = models.Constraint('CHECK(rate >= 0)', "Rate cannot be negative.")

    @api.depends('partner_id', 'date', 'company_id')
    def _compute_rate_chart_id(self):
        for dispatch in self:
            if dispatch.partner_id and dispatch.date:
                dispatch.rate_chart_id = self.env['dairy.rate.chart']._find_chart(
                    dispatch.partner_id, dispatch.date, dispatch.company_id or self.env.company)
            else:
                dispatch.rate_chart_id = False

    @api.depends('rate_chart_id', 'fat', 'snf')
    def _compute_rate(self):
        for dispatch in self:
            if dispatch.rate_chart_id:
                dispatch.rate = dispatch.rate_chart_id._get_rate(dispatch.fat, dispatch.snf)
            elif not dispatch.rate:
                dispatch.rate = 0.0

    @api.depends('litres', 'received_litres', 'rejected_litres', 'rate')
    def _compute_quantities(self):
        for dispatch in self:
            received = dispatch.received_litres or dispatch.litres
            dispatch.shortage_litres = max(dispatch.litres - received, 0.0) if dispatch.received_litres else 0.0
            dispatch.billable_litres = max(received - dispatch.rejected_litres, 0.0)
            dispatch.amount = dispatch.billable_litres * dispatch.rate

    def _session_domain(self):
        self.ensure_one()
        return [('session', '=', self.session)] if self.session in ('morning', 'evening') else []

    @api.depends('date', 'session', 'litres', 'company_id')
    def _compute_over_dispatch(self):
        for dispatch in self:
            if not dispatch.date:
                dispatch.sellable_available = dispatch.dispatched_total = 0.0
                dispatch.over_dispatch = False
                continue
            company = dispatch.company_id or self.env.company
            milk_domain = [('date', '=', dispatch.date), ('company_id', '=', company.id)] + dispatch._session_domain()
            sellable = sum(
                self.env['dairy.milk.record'].sudo().search(milk_domain).mapped('sellable_litres'))
            other_domain = [
                ('date', '=', dispatch.date), ('company_id', '=', company.id),
                ('state', '!=', 'cancelled'), ('id', '!=', dispatch._origin.id or 0),
            ]
            if dispatch.session in ('morning', 'evening'):
                other_domain.append(('session', 'in', (dispatch.session, 'day')))
            others = sum(self.search(other_domain).mapped('litres'))
            total = others + (dispatch.litres if dispatch.state != 'cancelled' else 0.0)
            dispatch.sellable_available = sellable
            dispatch.dispatched_total = total
            dispatch.over_dispatch = total > sellable + 0.001

    @api.constrains('received_litres', 'rejected_litres', 'litres')
    def _check_quantities(self):
        for dispatch in self:
            base = dispatch.received_litres or dispatch.litres
            if dispatch.rejected_litres > base:
                raise ValidationError(self.env._("Rejected litres cannot be more than the litres received."))

    @api.onchange('litres', 'date', 'session')
    def _onchange_over_dispatch(self):
        if self.litres and self.over_dispatch:
            return {'warning': {
                'title': self.env._("More milk than recorded"),
                'message': self.env._(
                    "Dispatched %(dispatched).2f L but only %(sellable).2f L of sellable milk is recorded for this "
                    "date and session. You can still save; please check the milk entries.",
                    dispatched=self.dispatched_total, sellable=self.sellable_available),
            }}
        return None

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('dairy.milk.dispatch') or '/'
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_billed(self):
        if any(dispatch.state == 'billed' for dispatch in self):
            raise UserError(self.env._("Billed dispatches cannot be deleted. Cancel the sales order or invoice first."))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_confirm(self):
        for dispatch in self.filtered(lambda d: d.state == 'draft'):
            dispatch.state = 'confirmed'
            if dispatch.over_dispatch:
                dispatch.message_post(body=self.env._(
                    "Warning: %(dispatched).2f L dispatched against %(sellable).2f L of sellable milk recorded.",
                    dispatched=dispatch.dispatched_total, sellable=dispatch.sellable_available))
        return True

    def action_cancel(self):
        for dispatch in self:
            if dispatch.sale_order_id.state == 'sale' or dispatch.invoice_id.state == 'posted':
                raise UserError(self.env._(
                    "%(name)s is linked to a confirmed sales order or posted invoice. Cancel that first.",
                    name=dispatch.name))
        self.write({'state': 'cancelled'})
        return True

    def action_draft(self):
        self.filtered(lambda d: d.state == 'cancelled').write({'state': 'draft'})
        return True

    def _get_milk_product(self):
        self.ensure_one()
        product = self.company_id._dairy_get_milk_product()
        if not product:
            raise UserError(self.env._("Set a Milk Product in Dairy Farm settings."))
        return product

    def _line_description(self):
        self.ensure_one()
        parts = [self.env._("Milk dispatch %(name)s on %(date)s", name=self.name, date=self.date)]
        if self.fat or self.snf:
            parts.append(self.env._("Fat %(fat).2f%%, SNF %(snf).2f%%", fat=self.fat, snf=self.snf))
        return ", ".join(parts)

    def _check_billable(self):
        for dispatch in self:
            if dispatch.state != 'confirmed':
                raise UserError(self.env._("Only dispatched (confirmed) entries can be billed."))
            if dispatch.sale_order_id or dispatch.invoice_id:
                raise UserError(self.env._("%(name)s is already billed.", name=dispatch.name))
            if dispatch.billable_litres <= 0:
                raise UserError(self.env._("%(name)s has no billable litres.", name=dispatch.name))

    def action_create_sale_order(self):
        """Create one confirmed sales order per customer for the selected dispatches."""
        self._check_billable()
        orders = self.env['sale.order']
        for (partner, company), dispatches in self.grouped(lambda d: (d.partner_id, d.company_id)).items():
            order = self.env['sale.order'].with_company(company).create({
                'partner_id': partner.id,
                'company_id': company.id,
                'origin': ", ".join(dispatches.mapped('name')),
                'order_line': [Command.create({
                    'product_id': dispatch._get_milk_product().id,
                    'name': dispatch._line_description(),
                    'product_uom_qty': dispatch.billable_litres,
                    'price_unit': dispatch.rate,
                }) for dispatch in dispatches],
            })
            order.action_confirm()
            dispatches.write({'sale_order_id': order.id, 'state': 'billed'})
            orders |= order
        return self._action_open(orders, 'sale.order')

    def action_create_invoice(self):
        """Create one draft customer invoice per customer, for farms that do not use sales orders."""
        self._check_billable()
        invoices = self.env['account.move']
        for (partner, company), dispatches in self.grouped(lambda d: (d.partner_id, d.company_id)).items():
            invoice = self.env['account.move'].with_company(company).create({
                'move_type': 'out_invoice',
                'partner_id': partner.id,
                'company_id': company.id,
                'invoice_date': max(dispatches.mapped('date')),
                'invoice_origin': ", ".join(dispatches.mapped('name')),
                'invoice_line_ids': [Command.create({
                    'product_id': dispatch._get_milk_product().id,
                    'name': dispatch._line_description(),
                    'quantity': dispatch.billable_litres,
                    'price_unit': dispatch.rate,
                }) for dispatch in dispatches],
            })
            dispatches.write({'invoice_id': invoice.id, 'state': 'billed'})
            invoices |= invoice
        return self._action_open(invoices, 'account.move')

    def _action_open(self, records, model):
        action = {'type': 'ir.actions.act_window', 'res_model': model}
        if len(records) == 1:
            action.update({'view_mode': 'form', 'res_id': records.id})
        else:
            action.update({'view_mode': 'list,form', 'domain': [('id', 'in', records.ids)]})
        return action

    def action_view_sale_order(self):
        self.ensure_one()
        return self._action_open(self.sale_order_id, 'sale.order')

    def action_view_invoice(self):
        self.ensure_one()
        return self._action_open(self.invoice_id, 'account.move')
