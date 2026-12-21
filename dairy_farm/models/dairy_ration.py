from odoo import api, fields, models
from odoo.exceptions import UserError


class DairyRation(models.Model):
    _name = 'dairy.ration'
    _description = "Ration Template"
    _inherit = ['mail.thread']
    _order = 'shed_id, name'
    _check_company_auto = True

    name = fields.Char(required=True, tracking=True)
    shed_id = fields.Many2one(
        'dairy.shed', string="Shed / Group", required=True, ondelete='cascade', tracking=True, check_company=True)
    head_count = fields.Integer(related='shed_id.head_count', string="Animals in Shed")
    line_ids = fields.One2many('dairy.ration.line', 'ration_id', string="Feeds", copy=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    est_daily_cost = fields.Monetary(
        string="Estimated Cost per Day", compute='_compute_est_daily_cost',
        groups='dairy_farm.group_dairy_manager')
    active = fields.Boolean(default=True)
    note = fields.Text()

    @api.depends('line_ids.daily_qty', 'line_ids.product_id')
    def _compute_est_daily_cost(self):
        for ration in self:
            ration.est_daily_cost = sum(line.daily_qty * line.product_id.standard_price for line in ration.line_ids)

    def action_create_feed_logs(self):
        """Create today's draft feed log lines from this ration for the shed's current head count."""
        today = fields.Date.context_today(self)
        logs = self.env['dairy.feed.log']
        for ration in self:
            if not ration.head_count:
                raise UserError(self.env._("Shed %(shed)s has no animals.", shed=ration.shed_id.display_name))
            logs |= logs.create([{
                'date': today,
                'shed_id': ration.shed_id.id,
                'ration_id': ration.id,
                'product_id': line.product_id.id,
                'quantity': line.daily_qty,
                'company_id': ration.company_id.id,
            } for line in ration.line_ids if line.daily_qty > 0])
        action = self.env['ir.actions.act_window']._for_xml_id('dairy_farm.action_dairy_feed_log')
        action['domain'] = [('id', 'in', logs.ids)]
        return action


class DairyRationLine(models.Model):
    _name = 'dairy.ration.line'
    _description = "Ration Line"
    _order = 'ration_id, sequence, id'

    ration_id = fields.Many2one('dairy.ration', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one('product.product', string="Feed", required=True, ondelete='restrict')
    uom_id = fields.Many2one(related='product_id.uom_id', string="Unit")
    qty_per_animal = fields.Float(string="Qty per Animal per Day", required=True, digits='Product Unit')
    daily_qty = fields.Float(string="Qty per Day (Shed)", compute='_compute_daily_qty', digits='Product Unit')

    _qty_positive = models.Constraint('CHECK(qty_per_animal >= 0)', "Quantity cannot be negative.")

    @api.depends('qty_per_animal', 'ration_id.head_count')
    def _compute_daily_qty(self):
        for line in self:
            line.daily_qty = line.qty_per_animal * line.ration_id.head_count
