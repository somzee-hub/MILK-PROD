from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from ..models.dairy_milk_record import SESSIONS


class DairyMilkEntryWizard(models.TransientModel):
    _name = 'dairy.milk.entry.wizard'
    _description = "Milk Entry for One Session"

    date = fields.Date(required=True, default=fields.Date.context_today)
    session = fields.Selection(SESSIONS, required=True, default='morning')
    shed_id = fields.Many2one(
        'dairy.shed', string="Shed / Group", help="Leave empty to list all lactating animals.")
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    line_ids = fields.One2many('dairy.milk.entry.wizard.line', 'wizard_id', string="Animals")
    total_litres = fields.Float(compute='_compute_total_litres', digits=(10, 2))

    @api.depends('line_ids.litres')
    def _compute_total_litres(self):
        for wizard in self:
            wizard.total_litres = sum(wizard.line_ids.mapped('litres'))

    @api.model
    def _prepare_line_commands(self, date, session, shed, company):
        domain = [('state', '=', 'lactating'), ('company_id', '=', company.id)]
        if shed:
            domain.append(('shed_id', '=', shed.id))
        animals = self.env['dairy.animal'].search(domain, order='shed_id, tag_number')
        existing = {
            record.animal_id.id: record
            for record in self.env['dairy.milk.record'].search([
                ('animal_id', 'in', animals.ids), ('date', '=', date), ('session', '=', session)])
        }
        commands = [Command.clear()]
        for animal in animals:
            record = existing.get(animal.id)
            under_withdrawal = animal._is_under_withdrawal_on(date)
            commands.append(Command.create({
                'animal_id': animal.id,
                'record_id': record.id if record else False,
                'litres': record.litres if record else 0.0,
                'fat': record.fat if record else 0.0,
                'snf': record.snf if record else 0.0,
                'under_withdrawal': under_withdrawal,
                'sellable': record.sellable if record else not under_withdrawal,
            }))
        return commands

    @api.onchange('date', 'session', 'shed_id')
    def _onchange_load_animals(self):
        if self.date and self.session:
            self.line_ids = self._prepare_line_commands(
                self.date, self.session, self.shed_id, self.company_id or self.env.company)

    def action_save(self):
        self.ensure_one()
        MilkRecord = self.env['dairy.milk.record']
        to_create = []
        saved = MilkRecord
        for line in self.line_ids:
            values = {'litres': line.litres, 'fat': line.fat, 'snf': line.snf, 'sellable': line.sellable}
            if line.record_id:
                line.record_id.write(values)
                saved |= line.record_id
            elif line.litres > 0:
                values.update({'animal_id': line.animal_id.id, 'date': self.date, 'session': self.session})
                to_create.append(values)
        saved |= MilkRecord.create(to_create)
        if not saved:
            raise UserError(self.env._("Enter litres for at least one animal."))
        action = self.env['ir.actions.act_window']._for_xml_id('dairy_farm.action_dairy_milk_record')
        action['domain'] = [('date', '=', self.date), ('session', '=', self.session)]
        action['context'] = {}
        return action


class DairyMilkEntryWizardLine(models.TransientModel):
    _name = 'dairy.milk.entry.wizard.line'
    _description = "Milk Entry Line"

    wizard_id = fields.Many2one('dairy.milk.entry.wizard', required=True, ondelete='cascade')
    animal_id = fields.Many2one('dairy.animal', string="Animal", required=True)
    shed_id = fields.Many2one(related='animal_id.shed_id', string="Shed")
    record_id = fields.Many2one('dairy.milk.record')
    litres = fields.Float(digits=(10, 2))
    fat = fields.Float(string="Fat %", digits=(5, 2))
    snf = fields.Float(string="SNF %", digits=(5, 2))
    under_withdrawal = fields.Boolean(string="Withdrawal")
    sellable = fields.Boolean(string="For Sale", default=True)

    @api.onchange('sellable')
    def _onchange_sellable(self):
        if self.sellable and self.under_withdrawal:
            self.sellable = False
            return {'warning': {
                'title': self.env._("Milk withdrawal"),
                'message': self.env._(
                    "%(animal)s is under milk withdrawal. Its milk cannot be marked for sale.",
                    animal=self.animal_id.display_name),
            }}
        return None
