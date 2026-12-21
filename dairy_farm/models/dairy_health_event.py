from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

HEALTH_TYPES = [
    ('vaccination', "Vaccination"),
    ('deworming', "Deworming"),
    ('treatment', "Treatment"),
    ('vet_visit', "Vet Visit"),
]


class DairyHealthEvent(models.Model):
    _name = 'dairy.health.event'
    _description = "Health Event"
    _inherit = ['mail.thread', 'mail.activity.mixin', 'dairy.stock.mixin', 'dairy.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string="Reference", required=True, readonly=True, copy=False, default='/')
    animal_id = fields.Many2one(
        'dairy.animal', string="Animal", required=True, ondelete='cascade', index=True, check_company=True,
        domain="[('state', 'in', ('calf', 'heifer', 'lactating', 'dry', 'bull'))]")
    shed_id = fields.Many2one(related='animal_id.shed_id', string="Shed / Group")
    company_id = fields.Many2one(related='animal_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True, index=True)
    event_type = fields.Selection(HEALTH_TYPES, string="Type", required=True, default='treatment', tracking=True)
    state = fields.Selection(
        [('planned', "Planned"), ('done', "Done"), ('cancelled', "Cancelled")],
        required=True, default='done', tracking=True, index=True)
    schedule_id = fields.Many2one('dairy.vaccine.schedule', string="Schedule", ondelete='set null', readonly=True)
    reason = fields.Char(string="Disease / Reason")
    product_id = fields.Many2one('product.product', string="Medicine", ondelete='restrict')
    dose = fields.Char()
    medicine_qty = fields.Float(
        string="Qty Taken from Stock", digits='Product Unit',
        help="Quantity of the medicine taken from the farm store. Leave at zero if not stocked.")
    move_id = fields.Many2one('stock.move', string="Stock Move", readonly=True, copy=False)
    cost = fields.Monetary(string="Cost", groups='dairy_farm.group_dairy_manager')
    vet_name = fields.Char(string="Vet / Given By")
    follow_up_date = fields.Date(string="Follow-up Date")
    withdrawal_days = fields.Integer(
        string="Milk Withdrawal (Days)", default=0,
        help="Days after this event during which milk must not be sold. Take this from the medicine label or your vet.")
    withdrawal_end_date = fields.Date(
        string="Withdrawal Ends", compute='_compute_withdrawal_end_date', store=True)
    is_overdue = fields.Boolean(compute='_compute_is_overdue')
    follow_up_reminded = fields.Boolean(copy=False)
    note = fields.Text(string="Notes")

    _withdrawal_positive = models.Constraint('CHECK(withdrawal_days >= 0)', "Withdrawal days cannot be negative.")
    _qty_positive = models.Constraint('CHECK(medicine_qty >= 0)', "Quantity cannot be negative.")

    @api.depends('date', 'withdrawal_days')
    def _compute_withdrawal_end_date(self):
        for event in self:
            if event.date and event.withdrawal_days > 0:
                event.withdrawal_end_date = event.date + timedelta(days=event.withdrawal_days)
            else:
                event.withdrawal_end_date = False

    @api.depends('state', 'date')
    def _compute_is_overdue(self):
        today = fields.Date.context_today(self)
        for event in self:
            event.is_overdue = event.state == 'planned' and event.date < today

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('dairy.health.event') or '/'
        events = super().create(vals_list)
        events.filtered(lambda e: e.state == 'done')._consume_medicine()
        events._flag_milk_records()
        return events

    def write(self, vals):
        result = super().write(vals)
        if {'state', 'date', 'withdrawal_days', 'animal_id'} & set(vals):
            self._flag_milk_records()
        return result

    def _flag_milk_records(self):
        """Mark milk already recorded inside a withdrawal window as not for sale."""
        for event in self.filtered(lambda e: e.state == 'done' and e.withdrawal_end_date):
            records = self.env['dairy.milk.record'].sudo().search([
                ('animal_id', '=', event.animal_id.id),
                ('date', '>=', event.date),
                ('date', '<=', event.withdrawal_end_date),
                ('sellable', '=', True),
            ])
            if records:
                records.write({'sellable': False})

    @api.ondelete(at_uninstall=False)
    def _unlink_except_stock_moved(self):
        if any(event.move_id for event in self):
            raise UserError(self.env._(
                "This health event has already taken medicine from stock and cannot be deleted. "
                "Correct the stock in Inventory if needed."))

    def _consume_medicine(self):
        for event in self:
            if event.move_id or not event.product_id or event.medicine_qty <= 0:
                continue
            company = event.company_id
            move = event._dairy_create_done_move(
                event.product_id, event.medicine_qty,
                company._dairy_get_feed_location(), company._dairy_get_consumption_location(),
                event.name)
            if move:
                event.sudo().move_id = move

    def action_done(self):
        today = fields.Date.context_today(self)
        for event in self:
            if event.state != 'planned':
                continue
            values = {'state': 'done'}
            if event.date > today:
                values['date'] = today
            event.write(values)
            event.activity_ids.action_feedback(feedback=self.env._("Done"))
        self._consume_medicine()
        return True

    def action_cancel(self):
        if any(event.move_id for event in self):
            raise UserError(self.env._("Events that took medicine from stock cannot be cancelled."))
        self.write({'state': 'cancelled'})
        self.activity_ids.unlink()
        return True

    def action_reset_planned(self):
        self.filtered(lambda e: e.state == 'cancelled').write({'state': 'planned'})
        return True

    @api.model
    def _dairy_follow_up_reminders(self, company):
        today = fields.Date.context_today(self)
        lead = timedelta(days=company.dairy_reminder_lead_days or 0)
        events = self.search([
            ('company_id', '=', company.id),
            ('state', '=', 'done'),
            ('follow_up_date', '!=', False),
            ('follow_up_reminded', '=', False),
            ('follow_up_date', '>=', today - timedelta(days=30)),
            ('follow_up_date', '<=', today + lead),
        ])
        for event in events:
            event._dairy_schedule_activity(
                'dairy_farm.mail_activity_dairy_health_follow_up', event.follow_up_date,
                self.env._("Health follow-up"), event.reason or '')
        events.write({'follow_up_reminded': True})
