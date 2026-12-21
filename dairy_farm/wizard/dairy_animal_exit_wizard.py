from odoo import Command, api, fields, models
from odoo.exceptions import UserError

ACTIVE_STATES = ('calf', 'heifer', 'lactating', 'dry', 'bull')


class DairyAnimalExitWizard(models.TransientModel):
    _name = 'dairy.animal.exit.wizard'
    _description = "Sell, Cull or Record Death"

    animal_ids = fields.Many2many('dairy.animal', string="Animals", required=True)
    exit_type = fields.Selection(
        [('sold', "Sold"), ('culled', "Culled"), ('dead', "Dead")], string="What Happened", required=True,
        default='sold')
    date = fields.Date(required=True, default=fields.Date.context_today)
    reason = fields.Char()
    partner_id = fields.Many2one('res.partner', string="Buyer")
    price = fields.Monetary(string="Price per Animal")
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)
    create_sale_order = fields.Boolean(string="Create Sales Order", default=True)

    @api.model
    def default_get(self, fields):
        values = super().default_get(fields)
        if 'animal_ids' in fields and not values.get('animal_ids') \
                and self.env.context.get('active_model') == 'dairy.animal' and self.env.context.get('active_ids'):
            values['animal_ids'] = [Command.set(self.env.context['active_ids'])]
        return values

    @api.onchange('exit_type')
    def _onchange_exit_type(self):
        if self.exit_type == 'dead':
            self.create_sale_order = False

    def action_apply(self):
        self.ensure_one()
        animals = self.animal_ids
        if any(state not in ACTIVE_STATES for state in animals.mapped('state')):
            raise UserError(self.env._("Some selected animals have already left the farm."))
        selling = self.exit_type in ('sold', 'culled') and bool(self.partner_id) and self.price > 0
        if self.exit_type == 'sold' and not self.partner_id:
            raise UserError(self.env._("Choose the buyer."))
        values = {
            'state': self.exit_type,
            'exit_date': self.date,
            'exit_reason': self.reason,
        }
        if selling:
            values.update({'sale_partner_id': self.partner_id.id, 'sale_price': self.price})
        animals.write(values)
        if selling and self.create_sale_order:
            self._create_sale_order(animals)
        animals.activity_ids.unlink()
        return {'type': 'ir.actions.act_window_close'}

    def _create_sale_order(self, animals):
        for company, company_animals in animals.grouped('company_id').items():
            product = company._dairy_get_cattle_product()
            if not product:
                raise UserError(self.env._("Set a Cattle Product in Dairy Farm settings."))
            order = self.env['sale.order'].with_company(company).create({
                'partner_id': self.partner_id.id,
                'company_id': company.id,
                'date_order': fields.Datetime.now(),
                'origin': ", ".join(company_animals.mapped('tag_number')),
                'order_line': [Command.create({
                    'product_id': product.id,
                    'name': self.env._("Animal %(animal)s", animal=animal.display_name),
                    'product_uom_qty': 1.0,
                    'price_unit': self.price,
                }) for animal in company_animals],
            })
            for animal, line in zip(company_animals, order.order_line):
                animal.write({'sale_order_id': order.id, 'sale_order_line_id': line.id})
