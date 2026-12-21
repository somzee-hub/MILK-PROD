from odoo import api, fields, models
from odoo.exceptions import UserError


class DairyWastageLog(models.Model):
    _name = 'dairy.wastage.log'
    _description = "Feed Wastage"
    _inherit = ['mail.thread', 'dairy.stock.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string="Reference", required=True, readonly=True, copy=False, default='/')
    date = fields.Date(required=True, default=fields.Date.context_today, index=True)
    product_id = fields.Many2one('product.product', string="Item", required=True, ondelete='restrict')
    quantity = fields.Float(required=True, digits='Product Unit')
    uom_id = fields.Many2one(related='product_id.uom_id', string="Unit")
    reason = fields.Selection([
        ('spoiled', "Spoiled / Mould"),
        ('rain', "Rain or Water Damage"),
        ('pests', "Rats or Pests"),
        ('spillage', "Spillage"),
        ('expired', "Expired"),
        ('other', "Other"),
    ], required=True, default='spoiled')
    location_id = fields.Many2one(
        'stock.location', string="Taken From", compute='_compute_location_id', store=True, readonly=False,
        ondelete='restrict', check_company=True)
    state = fields.Selection(
        [('draft', "Draft"), ('done', "Done")], required=True, default='draft', tracking=True, copy=False)
    move_id = fields.Many2one('stock.move', string="Scrap Move", readonly=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    cost = fields.Monetary(readonly=True, copy=False, groups='dairy_farm.group_dairy_manager')
    note = fields.Char(string="Notes")

    _qty_positive = models.Constraint('CHECK(quantity > 0)', "Quantity must be more than zero.")

    @api.depends('company_id')
    def _compute_location_id(self):
        for log in self:
            if not log.location_id:
                log.location_id = (log.company_id or self.env.company)._dairy_get_feed_location()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('dairy.wastage.log') or '/'
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_done(self):
        if any(log.state == 'done' for log in self):
            raise UserError(self.env._("Done wastage entries have moved stock and cannot be deleted."))

    def action_confirm(self):
        """Write the waste off through a standard Inventory scrap move."""
        for log in self.filtered(lambda w: w.state == 'draft'):
            scrap_location = log.company_id.scrap_location_id
            if not scrap_location:
                raise UserError(self.env._("No scrap location found for %(company)s.", company=log.company_id.name))
            move = log._dairy_create_done_move(
                log.product_id, log.quantity, log.location_id, scrap_location, log.name, scrap=True)
            unit_cost = log.product_id.sudo().with_company(log.company_id).standard_price
            log.sudo().write({'state': 'done', 'move_id': move.id, 'cost': unit_cost * log.quantity})
        return True
