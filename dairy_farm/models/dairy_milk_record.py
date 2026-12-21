from odoo import api, fields, models
from odoo.exceptions import ValidationError

SESSIONS = [('morning', "Morning"), ('evening', "Evening")]


class DairyMilkRecord(models.Model):
    _name = 'dairy.milk.record'
    _description = "Milk Record"
    _order = 'date desc, session, animal_id'
    _check_company_auto = True

    animal_id = fields.Many2one(
        'dairy.animal', string="Animal", required=True, ondelete='restrict', index=True, check_company=True,
        domain="[('sex', '=', 'female')]")
    company_id = fields.Many2one(related='animal_id.company_id', store=True, index=True)
    date = fields.Date(required=True, default=fields.Date.context_today, index=True)
    session = fields.Selection(SESSIONS, required=True, default='morning')
    litres = fields.Float(string="Litres", required=True, digits=(10, 2))
    fat = fields.Float(string="Fat %", digits=(5, 2))
    snf = fields.Float(string="SNF %", digits=(5, 2))
    shed_id = fields.Many2one(
        'dairy.shed', string="Shed / Group", compute='_compute_shed_id', store=True, index=True,
        help="Shed of the animal when the milk was recorded.")
    sellable = fields.Boolean(
        string="For Sale", compute='_compute_sellable', store=True, readonly=False,
        help="Untick when this milk must not be sold. Milk from animals under withdrawal can never be marked for sale.")
    sellable_litres = fields.Float(
        string="Sellable Litres", compute='_compute_sellable_litres', store=True, digits=(10, 2))
    under_withdrawal = fields.Boolean(compute='_compute_under_withdrawal')
    note = fields.Char(string="Notes")

    _animal_date_session_uniq = models.Constraint(
        'unique(animal_id, date, session)', "Milk for this animal and session is already recorded on this date.")
    _litres_positive = models.Constraint('CHECK(litres >= 0)', "Litres cannot be negative.")
    _fat_range = models.Constraint('CHECK(fat >= 0 AND fat <= 15)', "Fat % must be between 0 and 15.")
    _snf_range = models.Constraint('CHECK(snf >= 0 AND snf <= 15)', "SNF % must be between 0 and 15.")

    @api.depends('animal_id')
    def _compute_shed_id(self):
        for record in self:
            record.shed_id = record.animal_id.shed_id

    @api.depends('animal_id', 'date')
    def _compute_sellable(self):
        for record in self:
            record.sellable = not (record.animal_id and record.animal_id._is_under_withdrawal_on(record.date))

    @api.depends('litres', 'sellable')
    def _compute_sellable_litres(self):
        for record in self:
            record.sellable_litres = record.litres if record.sellable else 0.0

    @api.depends('animal_id', 'date', 'animal_id.health_event_ids.withdrawal_end_date')
    def _compute_under_withdrawal(self):
        for record in self:
            record.under_withdrawal = bool(record.animal_id) and record.animal_id._is_under_withdrawal_on(record.date)

    @api.constrains('sellable', 'date', 'animal_id')
    def _check_withdrawal(self):
        for record in self:
            if record.sellable and record.animal_id._is_under_withdrawal_on(record.date):
                raise ValidationError(self.env._(
                    "%(animal)s is under milk withdrawal on %(date)s. Its milk cannot be marked for sale.",
                    animal=record.animal_id.display_name, date=record.date))

    @api.onchange('sellable')
    def _onchange_sellable_withdrawal(self):
        if self.sellable and self.animal_id and self.animal_id._is_under_withdrawal_on(self.date):
            self.sellable = False
            return {'warning': {
                'title': self.env._("Milk withdrawal"),
                'message': self.env._(
                    "%(animal)s is under milk withdrawal. This milk is kept as not for sale.",
                    animal=self.animal_id.display_name),
            }}
        return None
