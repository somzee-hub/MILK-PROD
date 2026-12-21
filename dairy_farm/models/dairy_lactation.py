from odoo import api, fields, models


class DairyLactation(models.Model):
    _name = 'dairy.lactation'
    _description = "Lactation"
    _order = 'animal_id, number desc'

    animal_id = fields.Many2one('dairy.animal', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='animal_id.company_id', store=True, index=True)
    number = fields.Integer(string="Lactation No.", required=True)
    start_date = fields.Date(string="Calving Date", required=True)
    end_date = fields.Date(string="Dry Off Date")
    calving_event_id = fields.Many2one('dairy.breeding.event', string="Calving", ondelete='set null')
    days_in_milk = fields.Integer(string="Days in Milk", compute='_compute_yields')
    total_yield = fields.Float(string="Total Yield (L)", compute='_compute_yields', digits=(12, 2))
    peak_yield = fields.Float(string="Peak Daily Yield (L)", compute='_compute_yields', digits=(12, 2))
    avg_daily_yield = fields.Float(string="Avg Litres per Day", compute='_compute_yields', digits=(12, 2))
    milked_days = fields.Integer(string="Days Recorded", compute='_compute_yields')

    _animal_number_uniq = models.Constraint(
        'unique(animal_id, number)', "This lactation number already exists for the animal.")

    @api.depends('animal_id', 'number')
    def _compute_display_name(self):
        for lactation in self:
            lactation.display_name = self.env._(
                "%(animal)s, lactation %(number)s", animal=lactation.animal_id.display_name, number=lactation.number)

    @api.depends('start_date', 'end_date', 'animal_id')
    def _compute_yields(self):
        today = fields.Date.context_today(self)
        MilkRecord = self.env['dairy.milk.record']
        for lactation in self:
            if not lactation.start_date or not lactation.animal_id:
                lactation.update({
                    'days_in_milk': 0, 'total_yield': 0.0, 'peak_yield': 0.0,
                    'avg_daily_yield': 0.0, 'milked_days': 0,
                })
                continue
            end = lactation.end_date or today
            domain = [
                ('animal_id', '=', lactation.animal_id.id),
                ('date', '>=', lactation.start_date),
                ('date', '<=', end),
            ]
            daily = MilkRecord._read_group(domain, ['date:day'], ['litres:sum'])
            totals = [litres for _day, litres in daily]
            total = sum(totals)
            lactation.days_in_milk = max((end - lactation.start_date).days, 0)
            lactation.total_yield = total
            lactation.peak_yield = max(totals) if totals else 0.0
            lactation.milked_days = len(totals)
            lactation.avg_daily_yield = total / len(totals) if totals else 0.0
