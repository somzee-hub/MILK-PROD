from odoo import api, fields, models

ACTIVE_STATES = ('calf', 'heifer', 'lactating', 'dry', 'bull')


class DairyShed(models.Model):
    _name = 'dairy.shed'
    _description = "Shed / Group"
    _inherit = ['mail.thread']
    _order = 'sequence, name'

    name = fields.Char(required=True, tracking=True)
    sequence = fields.Integer(default=10)
    shed_type = fields.Selection([
        ('milking', "Milking"),
        ('dry', "Dry Cows"),
        ('heifer', "Heifers"),
        ('calf', "Calves"),
        ('bull', "Bulls"),
        ('isolation', "Sick / Isolation"),
        ('general', "General"),
    ], string="Type", required=True, default='general', tracking=True)
    capacity = fields.Integer(tracking=True)
    user_id = fields.Many2one(
        'res.users', string="Responsible", ondelete='set null',
        help="Reminders for animals in this shed go to this person.")
    animal_ids = fields.One2many(
        'dairy.animal', 'shed_id', string="Animals", domain=[('state', 'in', ACTIVE_STATES)])
    head_count = fields.Integer(compute='_compute_head_count')
    lactating_count = fields.Integer(compute='_compute_head_count')
    over_capacity = fields.Boolean(compute='_compute_head_count')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    note = fields.Text()

    _name_company_uniq = models.Constraint('unique(name, company_id)', "Shed names must be unique.")
    _capacity_positive = models.Constraint('CHECK(capacity >= 0)', "Capacity cannot be negative.")

    @api.depends('animal_ids.state', 'capacity')
    def _compute_head_count(self):
        counts = {}
        lactating = {}
        if self.ids:
            groups = self.env['dairy.animal']._read_group(
                [('shed_id', 'in', self.ids), ('state', 'in', ACTIVE_STATES)],
                ['shed_id', 'state'], ['__count'])
            for shed, state, count in groups:
                counts[shed.id] = counts.get(shed.id, 0) + count
                if state == 'lactating':
                    lactating[shed.id] = count
        for shed in self:
            shed.head_count = counts.get(shed.id, 0)
            shed.lactating_count = lactating.get(shed.id, 0)
            shed.over_capacity = bool(shed.capacity) and shed.head_count > shed.capacity

    def action_view_animals(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('dairy_farm.action_dairy_animal')
        action['domain'] = [('shed_id', '=', self.id)]
        action['context'] = {'default_shed_id': self.id}
        return action
