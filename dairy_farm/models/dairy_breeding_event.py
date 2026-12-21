from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

EVENT_TYPES = [
    ('heat', "Heat"),
    ('insemination', "Insemination"),
    ('pregnancy_check', "Pregnancy Check"),
    ('calving', "Calving"),
    ('dry_off', "Dry Off"),
    ('abortion', "Abortion / Pregnancy Loss"),
]


class DairyBreedingEvent(models.Model):
    _name = 'dairy.breeding.event'
    _description = "Breeding Event"
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'
    _check_company_auto = True

    animal_id = fields.Many2one(
        'dairy.animal', string="Animal", required=True, ondelete='cascade', index=True, check_company=True,
        domain="[('sex', '=', 'female')]")
    company_id = fields.Many2one(related='animal_id.company_id', store=True, index=True)
    date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    event_type = fields.Selection(EVENT_TYPES, string="Event", required=True, tracking=True)
    technician = fields.Char(string="Technician / Vet")
    note = fields.Text(string="Notes")

    # Insemination
    insemination_method = fields.Selection(
        [('ai', "Artificial Insemination"), ('natural', "Natural Service")], string="Method", default='ai')
    bull_id = fields.Many2one(
        'dairy.animal', string="Bull (on farm)", ondelete='set null', check_company=True,
        domain="[('sex', '=', 'male')]")
    semen_ref = fields.Char(string="Bull / Semen Reference", help="Bull name or semen straw code.")

    # Pregnancy check
    pregnancy_result = fields.Selection(
        [('positive', "Positive (Pregnant)"), ('negative', "Negative (Not Pregnant)")], string="Result")
    service_date = fields.Date(
        string="Service Date",
        help="Date of the service that led to this pregnancy. Leave empty to use the last insemination before this check.")
    expected_calving_date = fields.Date(compute='_compute_expected_dates')
    expected_dry_off_date = fields.Date(string="Expected Dry Off", compute='_compute_expected_dates')

    # Calving
    create_calf = fields.Boolean(string="Register Calf", default=True)
    calf_alive = fields.Boolean(string="Calf Born Alive", default=True)
    calf_tag_number = fields.Char(string="Calf Tag Number")
    calf_name = fields.Char()
    calf_sex = fields.Selection([('female', "Female"), ('male', "Male")], default='female')
    calf_breed_id = fields.Many2one('dairy.breed', string="Calf Breed", ondelete='set null')
    calf_weight = fields.Float(string="Calf Weight (kg)", digits=(6, 2))
    calving_ease = fields.Selection(
        [('normal', "Normal"), ('assisted', "Assisted"), ('difficult', "Difficult / Vet Needed")],
        default='normal')
    calf_id = fields.Many2one('dairy.animal', string="Calf", readonly=True, copy=False, ondelete='set null')
    lactation_id = fields.Many2one('dairy.lactation', string="Lactation Started", readonly=True, copy=False)

    @api.depends('animal_id', 'event_type', 'date')
    def _compute_display_name(self):
        labels = dict(EVENT_TYPES)
        for event in self:
            event.display_name = " ".join(filter(None, [
                labels.get(event.event_type, ''), event.animal_id.tag_number or '',
            ]))

    @api.depends('event_type', 'pregnancy_result', 'service_date', 'date', 'animal_id')
    def _compute_expected_dates(self):
        for event in self:
            if event.event_type == 'pregnancy_check' and event.pregnancy_result == 'positive' and event.animal_id:
                calving, dry_off = event.animal_id._get_expected_dates(event._get_service_date())
            else:
                calving, dry_off = False, False
            event.expected_calving_date = calving
            event.expected_dry_off_date = dry_off

    def _get_service_date(self):
        """Service date for a positive check: the entered date, else the last insemination on or before the check."""
        self.ensure_one()
        if self.service_date:
            return self.service_date
        inseminations = self.animal_id.breeding_event_ids.filtered(
            lambda e: e.event_type == 'insemination' and e.date and self.date and e.date <= self.date)
        return max(inseminations.mapped('date')) if inseminations else False

    def _get_last_insemination(self):
        self.ensure_one()
        inseminations = self.animal_id.breeding_event_ids.filtered(
            lambda e: e.event_type == 'insemination' and e.date <= self.date and e != self)
        return inseminations.sorted(lambda e: (e.date, e.id))[-1:]

    @api.constrains('event_type', 'pregnancy_result')
    def _check_pregnancy_result(self):
        for event in self:
            if event.event_type == 'pregnancy_check' and not event.pregnancy_result:
                raise ValidationError(self.env._("Enter the pregnancy check result."))

    @api.constrains('event_type', 'create_calf', 'calf_alive', 'calf_tag_number')
    def _check_calf(self):
        for event in self:
            if event.event_type == 'calving' and event.create_calf and event.calf_alive \
                    and not event.calf_tag_number and not event.calf_id:
                raise ValidationError(self.env._("Enter the calf's tag number, or untick Register Calf."))

    @api.constrains('date')
    def _check_date(self):
        today = fields.Date.context_today(self)
        for event in self:
            if event.date > today:
                raise ValidationError(self.env._("Breeding events cannot be dated in the future."))

    @api.model_create_multi
    def create(self, vals_list):
        events = super().create(vals_list)
        for event in events.sorted(lambda e: (e.date, e.id)):
            event._apply_to_animal()
        return events

    def write(self, vals):
        if 'event_type' in vals or 'animal_id' in vals:
            if any(event.event_type in ('calving', 'dry_off') for event in self):
                raise UserError(self.env._(
                    "Calving and dry-off events change the animal's record. Delete and re-enter them instead of "
                    "changing the event type or animal."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_calf_created(self):
        for event in self:
            if event.calf_id:
                raise UserError(self.env._(
                    "This calving created calf %(calf)s. Archive or delete the calf first.",
                    calf=event.calf_id.display_name))

    def _apply_to_animal(self):
        """Update the animal for calving and dry-off events."""
        self.ensure_one()
        animal = self.animal_id
        if self.event_type == 'calving':
            if animal.sex != 'female':
                raise UserError(self.env._("Only female animals can calve."))
            open_lactations = animal.lactation_ids.filtered(lambda lac: not lac.end_date)
            if open_lactations:
                open_lactations.write({'end_date': self.date})
            number = (animal.lactation_number or 0) + 1
            lactation = self.env['dairy.lactation'].create({
                'animal_id': animal.id,
                'number': number,
                'start_date': self.date,
                'calving_event_id': self.id,
            })
            animal.write({
                'lactation_number': number,
                'last_calving_date': self.date,
                'state': 'lactating',
            })
            values = {'lactation_id': lactation.id}
            if self.create_calf and self.calf_alive and self.calf_tag_number:
                values['calf_id'] = self._create_calf().id
            super(DairyBreedingEvent, self).write(values)
        elif self.event_type == 'dry_off':
            open_lactations = animal.lactation_ids.filtered(lambda lac: not lac.end_date)
            if open_lactations:
                open_lactations.write({'end_date': self.date})
            if animal.state == 'lactating':
                animal.state = 'dry'

    def _create_calf(self):
        self.ensure_one()
        mother = self.animal_id
        insemination = self._get_last_insemination()
        calf_shed = self.env['dairy.shed'].search(
            [('shed_type', '=', 'calf'), ('company_id', '=', mother.company_id.id)], limit=1)
        return self.env['dairy.animal'].create({
            'tag_number': self.calf_tag_number,
            'name': self.calf_name,
            'sex': self.calf_sex or 'female',
            'species': mother.species,
            'breed_id': (self.calf_breed_id or mother.breed_id).id,
            'birth_date': self.date,
            'mother_id': mother.id,
            'father_id': insemination.bull_id.id,
            'sire_name': insemination.semen_ref or insemination.bull_id.display_name or False,
            'source': 'born',
            'state': 'calf',
            'shed_id': (calf_shed or mother.shed_id).id,
            'company_id': mother.company_id.id,
        })

    def action_view_calf(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'dairy.animal',
            'res_id': self.calf_id.id,
            'view_mode': 'form',
        }
