from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

ACTIVE_STATES = ('calf', 'heifer', 'lactating', 'dry', 'bull')


class DairyVaccineSchedule(models.Model):
    _name = 'dairy.vaccine.schedule'
    _description = "Vaccination / Deworming Schedule"
    _inherit = ['mail.thread']
    _order = 'sequence, name'

    name = fields.Char(required=True, tracking=True, translate=True)
    sequence = fields.Integer(default=10)
    event_type = fields.Selection(
        [('vaccination', "Vaccination"), ('deworming', "Deworming")], required=True, default='vaccination')
    product_id = fields.Many2one('product.product', string="Vaccine / Medicine", ondelete='set null')
    dose = fields.Char(help="Dose as advised by your veterinarian, for example 5 ml.")
    species = fields.Selection(
        [('all', "All"), ('cow', "Cows only"), ('buffalo', "Buffaloes only")], required=True, default='all')
    sex = fields.Selection(
        [('all', "All"), ('female', "Females only"), ('male', "Males only")], required=True, default='all')
    min_age_months = fields.Integer(
        string="First Dose at Age (Months)", default=0,
        help="Animals younger than this are skipped. The first dose falls due at this age.")
    interval_months = fields.Integer(
        string="Repeat Every (Months)", required=True, default=12,
        help="Next dose falls due this many months after the last completed dose.")
    lead_days = fields.Integer(
        string="Remind Days Before", default=7,
        help="A planned entry and a reminder are created this many days before the due date.")
    withdrawal_days = fields.Integer(
        string="Milk Withdrawal (Days)", default=0,
        help="Copied to each planned entry. Check the product label and your vet's advice.")
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    note = fields.Text(string="Notes")
    planned_count = fields.Integer(compute='_compute_planned_count')

    _interval_positive = models.Constraint('CHECK(interval_months > 0)', "Repeat interval must be at least one month.")
    _min_age_positive = models.Constraint('CHECK(min_age_months >= 0)', "Age cannot be negative.")
    _withdrawal_positive = models.Constraint('CHECK(withdrawal_days >= 0)', "Withdrawal days cannot be negative.")

    def _compute_planned_count(self):
        counts = {}
        if self.ids:
            counts = {schedule.id: count for schedule, count in self.env['dairy.health.event']._read_group(
                [('schedule_id', 'in', self.ids), ('state', '=', 'planned')], ['schedule_id'], ['__count'])}
        for schedule in self:
            schedule.planned_count = counts.get(schedule.id, 0)

    def _eligible_animals(self):
        self.ensure_one()
        domain = [('company_id', '=', self.company_id.id), ('state', 'in', ACTIVE_STATES)]
        if self.species != 'all':
            domain.append(('species', '=', self.species))
        if self.sex != 'all':
            domain.append(('sex', '=', self.sex))
        animals = self.env['dairy.animal'].search(domain)
        if self.min_age_months:
            today = fields.Date.context_today(self)
            limit = today - relativedelta(months=self.min_age_months) + timedelta(days=self.lead_days or 0)
            animals = animals.filtered(lambda a: not a.birth_date or a.birth_date <= limit)
        return animals

    def _next_due_date(self, animal, last_done_by_animal):
        self.ensure_one()
        last_done = last_done_by_animal.get(animal.id)
        if last_done:
            return last_done + relativedelta(months=self.interval_months)
        # No dose recorded yet: due at the first-dose age, or today if the animal is already older.
        today = fields.Date.context_today(self)
        if animal.birth_date and self.min_age_months:
            return max(animal.birth_date + relativedelta(months=self.min_age_months), today)
        return today

    @api.model
    def _generate_due_events(self, company=None):
        """Create planned health events for animals that fall due within each schedule's lead time."""
        domain = [('company_id', '=', company.id)] if company else []
        schedules = self.search(domain) if not self else self
        HealthEvent = self.env['dairy.health.event']
        today = fields.Date.context_today(self)
        created = HealthEvent
        for schedule in schedules:
            animals = schedule._eligible_animals()
            if not animals:
                continue
            events = HealthEvent.search([('schedule_id', '=', schedule.id), ('animal_id', 'in', animals.ids),
                                         ('state', 'in', ('planned', 'done'))])
            planned_animals = set(events.filtered(lambda e: e.state == 'planned').animal_id.ids)
            last_done = {}
            for event in events.filtered(lambda e: e.state == 'done'):
                if event.date > last_done.get(event.animal_id.id, event.date.min):
                    last_done[event.animal_id.id] = event.date
            vals_list = []
            for animal in animals:
                if animal.id in planned_animals:
                    continue
                due = schedule._next_due_date(animal, last_done)
                if due <= today + timedelta(days=schedule.lead_days or 0):
                    vals_list.append({
                        'animal_id': animal.id,
                        'date': due,
                        'event_type': schedule.event_type,
                        'state': 'planned',
                        'schedule_id': schedule.id,
                        'reason': schedule.name,
                        'product_id': schedule.product_id.id,
                        'dose': schedule.dose,
                        'withdrawal_days': schedule.withdrawal_days,
                    })
            new_events = HealthEvent.create(vals_list)
            for event in new_events:
                event._dairy_schedule_activity(
                    'dairy_farm.mail_activity_dairy_vaccination', event.date,
                    self.env._("%(name)s due", name=schedule.name))
            created |= new_events
        return created

    def action_generate_due(self):
        created = self._generate_due_events()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success' if created else 'info',
                'message': self.env._("%(count)s planned entries created.", count=len(created)),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    def action_view_planned(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('dairy_farm.action_dairy_health_event')
        action['domain'] = [('schedule_id', '=', self.id), ('state', '=', 'planned')]
        return action
