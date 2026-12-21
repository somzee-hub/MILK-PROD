from odoo import api, fields, models
from odoo.exceptions import UserError


class DairyFeedLog(models.Model):
    _name = 'dairy.feed.log'
    _description = "Feed Log"
    _inherit = ['mail.thread', 'dairy.stock.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string="Reference", required=True, readonly=True, copy=False, default='/')
    date = fields.Date(required=True, default=fields.Date.context_today, index=True, tracking=True)
    shed_id = fields.Many2one(
        'dairy.shed', string="Shed / Group", ondelete='restrict', index=True, check_company=True,
        help="Leave empty for feed given across the whole farm.")
    ration_id = fields.Many2one('dairy.ration', string="Ration", ondelete='set null', check_company=True)
    product_id = fields.Many2one('product.product', string="Feed", required=True, ondelete='restrict', tracking=True)
    quantity = fields.Float(required=True, digits='Product Unit', tracking=True)
    uom_id = fields.Many2one(related='product_id.uom_id', string="Unit")
    location_id = fields.Many2one(
        'stock.location', string="Taken From", compute='_compute_locations', store=True, readonly=False,
        ondelete='restrict', check_company=True)
    location_dest_id = fields.Many2one(
        'stock.location', string="Consumed In", compute='_compute_locations', store=True, readonly=False,
        ondelete='restrict', check_company=True)
    state = fields.Selection(
        [('draft', "Draft"), ('done', "Done"), ('cancelled', "Cancelled")],
        required=True, default='draft', tracking=True, copy=False)
    move_id = fields.Many2one('stock.move', string="Stock Move", readonly=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    unit_cost = fields.Float(
        string="Unit Cost", readonly=True, copy=False, digits='Product Price',
        groups='dairy_farm.group_dairy_manager', help="Product cost when the feed was used.")
    total_cost = fields.Monetary(
        string="Cost", readonly=True, copy=False, groups='dairy_farm.group_dairy_manager')
    note = fields.Char(string="Notes")

    _qty_positive = models.Constraint('CHECK(quantity > 0)', "Quantity must be more than zero.")

    @api.depends('company_id')
    def _compute_locations(self):
        for log in self:
            company = log.company_id or self.env.company
            if not log.location_id:
                log.location_id = company._dairy_get_feed_location()
            if not log.location_dest_id:
                log.location_dest_id = company._dairy_get_consumption_location()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('dairy.feed.log') or '/'
        return super().create(vals_list)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_done(self):
        if any(log.state == 'done' for log in self):
            raise UserError(self.env._("Done feed logs have moved stock and cannot be deleted."))

    def action_confirm(self):
        for log in self.filtered(lambda f: f.state == 'draft'):
            move = log._dairy_create_done_move(
                log.product_id, log.quantity, log.location_id, log.location_dest_id, log.name)
            unit_cost = log.product_id.sudo().with_company(log.company_id).standard_price
            log.sudo().write({
                'state': 'done',
                'move_id': move.id,
                'unit_cost': unit_cost,
                'total_cost': unit_cost * log.quantity,
            })
        return True

    def action_cancel(self):
        if any(log.state == 'done' for log in self):
            raise UserError(self.env._("Done feed logs have moved stock and cannot be cancelled."))
        self.write({'state': 'cancelled'})
        return True

    def action_draft(self):
        self.filtered(lambda f: f.state == 'cancelled').write({'state': 'draft'})
        return True
