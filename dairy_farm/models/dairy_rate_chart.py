from odoo import api, fields, models
from odoo.exceptions import ValidationError


class DairyRateChart(models.Model):
    _name = 'dairy.rate.chart'
    _description = "Milk Rate Chart"
    _inherit = ['mail.thread']
    _order = 'date_from desc, id desc'

    name = fields.Char(required=True, tracking=True)
    partner_ids = fields.Many2many(
        'res.partner', string="Customers",
        help="Customers this chart applies to. Leave empty to use it for every customer without a chart of their own.")
    date_from = fields.Date(string="Valid From", tracking=True)
    date_to = fields.Date(string="Valid To", tracking=True)
    line_ids = fields.One2many('dairy.rate.chart.line', 'chart_id', string="Rates", copy=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    active = fields.Boolean(default=True)
    note = fields.Text()

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for chart in self:
            if chart.date_from and chart.date_to and chart.date_from > chart.date_to:
                raise ValidationError(self.env._("Valid To must be after Valid From."))

    @api.model
    def _find_chart(self, partner, date, company):
        """Return the best chart: one for this customer first, then a general one, valid on the date."""
        domain = [
            ('company_id', '=', company.id),
            '|', ('date_from', '=', False), ('date_from', '<=', date),
            '|', ('date_to', '=', False), ('date_to', '>=', date),
        ]
        charts = self.search(domain)
        commercial = partner.commercial_partner_id if partner else partner
        specific = charts.filtered(lambda c: commercial and (commercial in c.partner_ids or partner in c.partner_ids))
        general = charts.filtered(lambda c: not c.partner_ids)
        return (specific or general)[:1]

    def _get_rate(self, fat, snf):
        self.ensure_one()
        for line in self.line_ids.sorted('sequence'):
            if line._matches(fat, snf):
                return line.rate
        return 0.0


class DairyRateChartLine(models.Model):
    _name = 'dairy.rate.chart.line'
    _description = "Milk Rate Chart Line"
    _order = 'chart_id, sequence, fat_min, snf_min'

    chart_id = fields.Many2one('dairy.rate.chart', required=True, ondelete='cascade', index=True)
    currency_id = fields.Many2one(related='chart_id.currency_id')
    sequence = fields.Integer(default=10)
    fat_min = fields.Float(string="Fat % From", digits=(5, 2))
    fat_max = fields.Float(string="Fat % To", digits=(5, 2))
    snf_min = fields.Float(string="SNF % From", digits=(5, 2))
    snf_max = fields.Float(string="SNF % To", digits=(5, 2), help="Leave SNF From and To at zero to ignore SNF.")
    rate = fields.Monetary(string="Rate per Litre", required=True)

    _rate_positive = models.Constraint('CHECK(rate >= 0)', "Rate cannot be negative.")

    @api.constrains('fat_min', 'fat_max', 'snf_min', 'snf_max')
    def _check_ranges(self):
        for line in self:
            if line.fat_max and line.fat_min > line.fat_max:
                raise ValidationError(self.env._("Fat % From must not be greater than Fat % To."))
            if line.snf_max and line.snf_min > line.snf_max:
                raise ValidationError(self.env._("SNF % From must not be greater than SNF % To."))

    def _matches(self, fat, snf):
        self.ensure_one()
        fat_ok = fat >= self.fat_min and (not self.fat_max or fat <= self.fat_max)
        snf_ok = (not self.snf_min and not self.snf_max) or (
            snf >= self.snf_min and (not self.snf_max or snf <= self.snf_max))
        return fat_ok and snf_ok
