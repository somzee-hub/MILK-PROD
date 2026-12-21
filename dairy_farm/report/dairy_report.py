from odoo import fields, models
from odoo.tools import SQL


class DairyReportMixin(models.AbstractModel):
    _name = 'dairy.report.mixin'
    _description = "Dairy Report Helper"

    def _flush_sources(self):
        for model in ('dairy.milk.record', 'dairy.feed.log', 'dairy.milk.dispatch'):
            self.env[model].flush_model()


class DairyReportMilkDaily(models.Model):
    _name = 'dairy.report.milk.daily'
    _description = "Daily Milk and Feed by Shed"
    _inherit = ['dairy.report.mixin']
    _auto = False
    _order = 'date desc, shed_id'

    date = fields.Date(readonly=True)
    shed_id = fields.Many2one('dairy.shed', string="Shed / Group", readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    milk_litres = fields.Float(string="Milk (L)", readonly=True, digits=(12, 2))
    sellable_litres = fields.Float(string="Sellable (L)", readonly=True, digits=(12, 2))
    animals_milked = fields.Integer(readonly=True)
    avg_per_animal = fields.Float(
        string="Avg L per Animal", readonly=True, digits=(12, 2), aggregator='avg')
    feed_cost = fields.Monetary(readonly=True, groups='dairy_farm.group_dairy_manager')
    feed_cost_per_litre = fields.Monetary(
        string="Feed Cost per Litre", readonly=True, aggregator='avg', groups='dairy_farm.group_dairy_manager')

    @property
    def _table_sql(self) -> SQL:
        self._flush_sources()
        return SQL("""(
            WITH milk AS (
                SELECT r.date, r.shed_id, r.company_id,
                       SUM(r.litres) AS litres,
                       SUM(r.sellable_litres) AS sellable,
                       COUNT(DISTINCT r.animal_id) AS animals
                  FROM dairy_milk_record r
              GROUP BY r.date, r.shed_id, r.company_id
            ), feed AS (
                SELECT f.date, f.shed_id, f.company_id, SUM(f.total_cost) AS cost
                  FROM dairy_feed_log f
                 WHERE f.state = 'done'
              GROUP BY f.date, f.shed_id, f.company_id
            )
            SELECT ROW_NUMBER() OVER (ORDER BY COALESCE(m.date, f.date), COALESCE(m.shed_id, f.shed_id)) AS id,
                   COALESCE(m.date, f.date) AS date,
                   COALESCE(m.shed_id, f.shed_id) AS shed_id,
                   COALESCE(m.company_id, f.company_id) AS company_id,
                   COALESCE(m.litres, 0) AS milk_litres,
                   COALESCE(m.sellable, 0) AS sellable_litres,
                   COALESCE(m.animals, 0) AS animals_milked,
                   CASE WHEN COALESCE(m.animals, 0) > 0 THEN m.litres / m.animals ELSE 0 END AS avg_per_animal,
                   COALESCE(f.cost, 0) AS feed_cost,
                   CASE WHEN COALESCE(m.litres, 0) > 0 THEN COALESCE(f.cost, 0) / m.litres ELSE 0 END
                       AS feed_cost_per_litre
              FROM milk m
              FULL OUTER JOIN feed f
                ON f.date = m.date
               AND f.company_id = m.company_id
               AND f.shed_id IS NOT DISTINCT FROM m.shed_id
        )""")


class DairyReportFarmDaily(models.Model):
    _name = 'dairy.report.farm.daily'
    _description = "Daily Farm Summary"
    _inherit = ['dairy.report.mixin']
    _auto = False
    _order = 'date desc'

    date = fields.Date(readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    milk_litres = fields.Float(string="Milk (L)", readonly=True, digits=(12, 2))
    sellable_litres = fields.Float(string="Sellable (L)", readonly=True, digits=(12, 2))
    dispatched_litres = fields.Float(string="Dispatched (L)", readonly=True, digits=(12, 2))
    animals_milked = fields.Integer(readonly=True)
    avg_per_animal = fields.Float(
        string="Avg L per Lactating Animal", readonly=True, digits=(12, 2), aggregator='avg')
    feed_cost = fields.Monetary(readonly=True, groups='dairy_farm.group_dairy_manager')
    feed_cost_per_litre = fields.Monetary(
        string="Feed Cost per Litre", readonly=True, aggregator='avg', groups='dairy_farm.group_dairy_manager')

    @property
    def _table_sql(self) -> SQL:
        self._flush_sources()
        return SQL("""(
            WITH milk AS (
                SELECT r.date, r.company_id,
                       SUM(r.litres) AS litres,
                       SUM(r.sellable_litres) AS sellable,
                       COUNT(DISTINCT r.animal_id) AS animals
                  FROM dairy_milk_record r
              GROUP BY r.date, r.company_id
            ), feed AS (
                SELECT f.date, f.company_id, SUM(f.total_cost) AS cost
                  FROM dairy_feed_log f
                 WHERE f.state = 'done'
              GROUP BY f.date, f.company_id
            ), dispatch AS (
                SELECT d.date, d.company_id, SUM(d.litres) AS litres
                  FROM dairy_milk_dispatch d
                 WHERE d.state IN ('confirmed', 'billed')
              GROUP BY d.date, d.company_id
            ), days AS (
                SELECT date, company_id FROM milk
                UNION SELECT date, company_id FROM feed
                UNION SELECT date, company_id FROM dispatch
            )
            SELECT ROW_NUMBER() OVER (ORDER BY days.date, days.company_id) AS id,
                   days.date,
                   days.company_id,
                   COALESCE(m.litres, 0) AS milk_litres,
                   COALESCE(m.sellable, 0) AS sellable_litres,
                   COALESCE(d.litres, 0) AS dispatched_litres,
                   COALESCE(m.animals, 0) AS animals_milked,
                   CASE WHEN COALESCE(m.animals, 0) > 0 THEN m.litres / m.animals ELSE 0 END AS avg_per_animal,
                   COALESCE(f.cost, 0) AS feed_cost,
                   CASE WHEN COALESCE(m.litres, 0) > 0 THEN COALESCE(f.cost, 0) / m.litres ELSE 0 END
                       AS feed_cost_per_litre
              FROM days
              LEFT JOIN milk m ON m.date = days.date AND m.company_id = days.company_id
              LEFT JOIN feed f ON f.date = days.date AND f.company_id = days.company_id
              LEFT JOIN dispatch d ON d.date = days.date AND d.company_id = days.company_id
        )""")
