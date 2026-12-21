from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import Command, api, fields, models
from odoo.exceptions import UserError, ValidationError

ANIMAL_STATES = [
    ('calf', "Calf"),
    ('heifer', "Heifer"),
    ('lactating', "Lactating"),
    ('dry', "Dry"),
    ('bull', "Bull"),
    ('sold', "Sold"),
    ('dead', "Dead"),
    ('culled', "Culled"),
]
ACTIVE_STATES = ('calf', 'heifer', 'lactating', 'dry', 'bull')
EXIT_STATES = ('sold', 'dead', 'culled')


class DairyAnimal(models.Model):
    _name = 'dairy.animal'
    _description = "Animal"
    _inherit = ['mail.thread', 'mail.activity.mixin', 'image.mixin', 'dairy.activity.mixin']
    _order = 'tag_number'
    _rec_names_search = ['tag_number', 'name']
    _check_company_auto = True

    # ------------------------------------------------------------------
    # Identity
    # ------------------------------------------------------------------
    tag_number = fields.Char(string="Tag Number", required=True, tracking=True, copy=False, index=True)
    name = fields.Char(string="Name", tracking=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    color = fields.Integer()
    species = fields.Selection([('cow', "Cow"), ('buffalo', "Buffalo")], required=True, default='cow')
    sex = fields.Selection([('female', "Female"), ('male', "Male")], required=True, default='female', tracking=True)
    breed_id = fields.Many2one('dairy.breed', string="Breed", ondelete='restrict')
    birth_date = fields.Date(string="Date of Birth", tracking=True)
    age_months = fields.Integer(string="Age (Months)", compute='_compute_age')
    age_display = fields.Char(string="Age", compute='_compute_age')
    colour_marks = fields.Char(string="Colour / Marks")
    user_id = fields.Many2one(
        'res.users', string="Responsible", ondelete='set null',
        help="Reminders for this animal go to this person. If empty, the shed's responsible person is used.")
    note = fields.Html(string="Notes")

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------
    state = fields.Selection(
        ANIMAL_STATES, string="Status", required=True, default='calf', tracking=True,
        group_expand='_read_group_expand_state', index=True)
    is_pregnant = fields.Boolean(
        string="Pregnant", compute='_compute_breeding_status', store=True,
        help="Worked out from breeding events: a positive pregnancy check that is not yet followed by a calving or abortion.")
    status_display = fields.Char(string="Status Summary", compute='_compute_status_display')
    shed_id = fields.Many2one(
        'dairy.shed', string="Shed / Group", ondelete='restrict', tracking=True, index=True, check_company=True)

    # ------------------------------------------------------------------
    # Pedigree
    # ------------------------------------------------------------------
    mother_id = fields.Many2one(
        'dairy.animal', string="Mother (Dam)", ondelete='set null', check_company=True,
        domain="[('sex', '=', 'female')]")
    father_id = fields.Many2one(
        'dairy.animal', string="Father (Sire)", ondelete='set null', check_company=True,
        domain="[('sex', '=', 'male')]")
    sire_name = fields.Char(
        string="Sire / Semen Reference",
        help="Bull name or semen straw code when the sire is not an animal of this farm.")
    pedigree_notes = fields.Text(string="Pedigree Notes")
    calf_ids = fields.One2many('dairy.animal', 'mother_id', string="Calves")
    calf_count = fields.Integer(compute='_compute_counts')

    # ------------------------------------------------------------------
    # Source and exit
    # ------------------------------------------------------------------
    source = fields.Selection(
        [('born', "Born on Farm"), ('purchased', "Purchased")], required=True, default='born', tracking=True)
    purchase_date = fields.Date(tracking=True)
    vendor_id = fields.Many2one('res.partner', string="Bought From", ondelete='restrict', check_company=True)
    purchase_cost = fields.Monetary(
        string="Purchase Cost", tracking=True, groups='dairy_farm.group_dairy_manager')
    purchase_order_id = fields.Many2one(
        'purchase.order', string="Purchase Order", ondelete='set null', copy=False, check_company=True)
    vendor_bill_id = fields.Many2one(
        'account.move', string="Vendor Bill", ondelete='set null', copy=False, check_company=True,
        domain="[('move_type', '=', 'in_invoice')]")
    exit_date = fields.Date(string="Exit Date", tracking=True, copy=False)
    exit_reason = fields.Char(string="Exit Reason", copy=False)
    sale_partner_id = fields.Many2one(
        'res.partner', string="Sold To", ondelete='restrict', copy=False, check_company=True)
    sale_price = fields.Monetary(
        string="Sale Price", tracking=True, copy=False, groups='dairy_farm.group_dairy_manager')
    sale_order_id = fields.Many2one(
        'sale.order', string="Sales Order", ondelete='set null', copy=False, check_company=True)
    sale_order_line_id = fields.Many2one(
        'sale.order.line', string="Sales Order Line", ondelete='set null', copy=False)
    gain_loss = fields.Monetary(
        string="Gain / Loss on Sale", compute='_compute_gain_loss',
        groups='dairy_farm.group_dairy_manager',
        help="Sale price minus purchase cost. For animals born on the farm the cost basis is zero.")

    # ------------------------------------------------------------------
    # Breeding and lactation
    # ------------------------------------------------------------------
    breeding_event_ids = fields.One2many('dairy.breeding.event', 'animal_id', string="Breeding Events")
    lactation_ids = fields.One2many('dairy.lactation', 'animal_id', string="Lactations")
    lactation_number = fields.Integer(string="Lactation No.", tracking=True, copy=False)
    last_calving_date = fields.Date(tracking=True, copy=False)
    days_in_milk = fields.Integer(string="Days in Milk", compute='_compute_days_in_milk')
    last_insemination_date = fields.Date(compute='_compute_breeding_status', store=True)
    conception_date = fields.Date(compute='_compute_breeding_status', store=True)
    expected_calving_date = fields.Date(compute='_compute_breeding_status', store=True, tracking=True)
    expected_dry_off_date = fields.Date(string="Expected Dry Off", compute='_compute_breeding_status', store=True)
    current_lactation_id = fields.Many2one('dairy.lactation', compute='_compute_current_lactation')
    current_lactation_yield = fields.Float(
        string="Yield This Lactation (L)", compute='_compute_current_lactation', digits=(12, 2))
    peak_yield = fields.Float(string="Peak Daily Yield (L)", compute='_compute_current_lactation', digits=(12, 2))
    avg_daily_yield = fields.Float(
        string="Avg Litres per Day", compute='_compute_current_lactation', digits=(12, 2))

    # ------------------------------------------------------------------
    # Health and milk
    # ------------------------------------------------------------------
    health_event_ids = fields.One2many('dairy.health.event', 'animal_id', string="Health Events")
    milk_record_ids = fields.One2many('dairy.milk.record', 'animal_id', string="Milk Records")
    withdrawal_until = fields.Date(
        string="Milk Withdrawal Until", compute='_compute_withdrawal_until', store=True,
        help="Milk from this animal must not be sold up to and including this date.")
    under_withdrawal = fields.Boolean(
        string="Under Milk Withdrawal", compute='_compute_under_withdrawal', search='_search_under_withdrawal')
    milk_count = fields.Integer(compute='_compute_counts')
    breeding_count = fields.Integer(compute='_compute_counts')
    health_count = fields.Integer(compute='_compute_counts')

    _tag_company_uniq = models.Constraint(
        'unique(tag_number, company_id)', "This tag number is already used by another animal.")

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('tag_number', 'name')
    def _compute_display_name(self):
        for animal in self:
            animal.display_name = f"{animal.tag_number} {animal.name}" if animal.name else (animal.tag_number or '')

    @api.model
    def _read_group_expand_state(self, values, domain):
        return [key for key, _label in ANIMAL_STATES if key in ACTIVE_STATES or key in (values or [])]

    @api.depends('birth_date')
    def _compute_age(self):
        today = fields.Date.context_today(self)
        for animal in self:
            if animal.birth_date and animal.birth_date <= today:
                delta = relativedelta(today, animal.birth_date)
                animal.age_months = delta.years * 12 + delta.months
                if delta.years:
                    animal.age_display = self.env._("%(years)s y %(months)s m", years=delta.years, months=delta.months)
                else:
                    animal.age_display = self.env._("%(months)s m %(days)s d", months=delta.months, days=delta.days)
            else:
                animal.age_months = 0
                animal.age_display = False

    @api.depends('state', 'is_pregnant', 'under_withdrawal')
    def _compute_status_display(self):
        labels = dict(self._fields['state']._description_selection(self.env))
        for animal in self:
            parts = [labels.get(animal.state, '')]
            if animal.is_pregnant:
                parts.append(self.env._("Pregnant"))
            if animal.under_withdrawal:
                parts.append(self.env._("Withdrawal"))
            animal.status_display = ", ".join(p for p in parts if p)

    @api.depends(
        'breeding_event_ids.event_type', 'breeding_event_ids.date', 'breeding_event_ids.pregnancy_result',
        'breeding_event_ids.service_date', 'company_id.dairy_gestation_days', 'company_id.dairy_dry_off_days')
    def _compute_breeding_status(self):
        for animal in self:
            events = animal.breeding_event_ids.sorted(lambda e: (e.date, e._origin.id or 0))
            inseminations = events.filtered(lambda e: e.event_type == 'insemination')
            animal.last_insemination_date = inseminations[-1:].date if inseminations else False
            pregnant = False
            conception = False
            for event in events:
                if event.event_type == 'pregnancy_check' and event.pregnancy_result == 'positive':
                    pregnant = True
                    conception = event._get_service_date()
                elif event.event_type == 'pregnancy_check' and event.pregnancy_result == 'negative':
                    pregnant = False
                    conception = False
                elif event.event_type in ('calving', 'abortion'):
                    pregnant = False
                    conception = False
            animal.is_pregnant = pregnant
            animal.conception_date = conception
            expected_calving, expected_dry_off = animal._get_expected_dates(conception if pregnant else False)
            animal.expected_calving_date = expected_calving
            animal.expected_dry_off_date = expected_dry_off

    def _get_expected_dates(self, conception_date):
        """Return (expected calving, expected dry-off) for a conception date using company settings."""
        self.ensure_one()
        if not conception_date:
            return False, False
        company = self.company_id or self.env.company
        gestation = company.dairy_gestation_days or 283
        dry_off_days = company.dairy_dry_off_days or 0
        expected_calving = conception_date + timedelta(days=gestation)
        return expected_calving, expected_calving - timedelta(days=dry_off_days)

    @api.depends('state', 'last_calving_date')
    def _compute_days_in_milk(self):
        today = fields.Date.context_today(self)
        for animal in self:
            if animal.state == 'lactating' and animal.last_calving_date:
                animal.days_in_milk = (today - animal.last_calving_date).days
            else:
                animal.days_in_milk = 0

    @api.depends('lactation_ids.end_date', 'lactation_ids.number')
    def _compute_current_lactation(self):
        for animal in self:
            lactation = animal.lactation_ids.filtered(lambda lac: not lac.end_date).sorted('number', reverse=True)[:1]
            if not lactation:
                lactation = animal.lactation_ids.sorted('number', reverse=True)[:1]
            animal.current_lactation_id = lactation
            animal.current_lactation_yield = lactation.total_yield
            animal.peak_yield = lactation.peak_yield
            animal.avg_daily_yield = lactation.avg_daily_yield

    @api.depends('health_event_ids.withdrawal_end_date', 'health_event_ids.state')
    def _compute_withdrawal_until(self):
        for animal in self:
            dates = animal.health_event_ids.filtered(
                lambda e: e.state == 'done' and e.withdrawal_end_date).mapped('withdrawal_end_date')
            animal.withdrawal_until = max(dates) if dates else False

    @api.depends('withdrawal_until')
    def _compute_under_withdrawal(self):
        today = fields.Date.context_today(self)
        for animal in self:
            animal.under_withdrawal = bool(animal.withdrawal_until and animal.withdrawal_until >= today)

    def _search_under_withdrawal(self, operator, value):
        if operator not in ('=', '!=', 'in', 'not in'):
            return NotImplemented
        today = fields.Date.context_today(self)
        positive = (operator == '=' and value) or (operator == '!=' and not value) or (
            operator == 'in' and True in value) or (operator == 'not in' and True not in value)
        if positive:
            return [('withdrawal_until', '>=', today)]
        return ['|', ('withdrawal_until', '=', False), ('withdrawal_until', '<', today)]

    def _compute_counts(self):
        def count_by(model, field):
            if not self.ids:
                return {}
            return {rec.id: count for rec, count in self.env[model]._read_group(
                [(field, 'in', self.ids)], [field], ['__count'])}
        milk = count_by('dairy.milk.record', 'animal_id')
        breeding = count_by('dairy.breeding.event', 'animal_id')
        health = count_by('dairy.health.event', 'animal_id')
        calves = count_by('dairy.animal', 'mother_id')
        for animal in self:
            animal.milk_count = milk.get(animal.id, 0)
            animal.breeding_count = breeding.get(animal.id, 0)
            animal.health_count = health.get(animal.id, 0)
            animal.calf_count = calves.get(animal.id, 0)

    @api.depends('state', 'sale_price', 'purchase_cost', 'source')
    def _compute_gain_loss(self):
        for animal in self:
            if animal.state in ('sold', 'culled') and animal.sale_price:
                cost = animal.purchase_cost if animal.source == 'purchased' else 0.0
                animal.gain_loss = animal.sale_price - cost
            else:
                animal.gain_loss = 0.0

    # ------------------------------------------------------------------
    # Constraints
    # ------------------------------------------------------------------
    @api.constrains('mother_id', 'father_id')
    def _check_parents(self):
        for animal in self:
            if animal.mother_id == animal or animal.father_id == animal:
                raise ValidationError(self.env._("An animal cannot be its own parent."))
            if animal.mother_id and animal.mother_id.sex != 'female':
                raise ValidationError(self.env._("The mother of %(animal)s must be a female.", animal=animal.display_name))
            if animal.father_id and animal.father_id.sex != 'male':
                raise ValidationError(self.env._("The father of %(animal)s must be a male.", animal=animal.display_name))

    @api.constrains('birth_date')
    def _check_birth_date(self):
        today = fields.Date.context_today(self)
        for animal in self:
            if animal.birth_date and animal.birth_date > today:
                raise ValidationError(self.env._("Date of birth cannot be in the future."))

    @api.constrains('sex', 'state')
    def _check_sex_state(self):
        for animal in self:
            if animal.sex == 'male' and animal.state in ('heifer', 'lactating', 'dry'):
                raise ValidationError(self.env._(
                    "%(animal)s is male and cannot be a heifer, lactating or dry.", animal=animal.display_name))
            if animal.sex == 'female' and animal.state == 'bull':
                raise ValidationError(self.env._(
                    "%(animal)s is female and cannot have the status Bull.", animal=animal.display_name))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _is_under_withdrawal_on(self, date):
        """True if a completed health event puts this animal's milk on withdrawal on the given date."""
        self.ensure_one()
        if not date:
            return False
        return any(
            event.state == 'done' and event.withdrawal_end_date and event.date <= date <= event.withdrawal_end_date
            for event in self.health_event_ids
        )

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _action_related(self, xmlid, domain, context):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(xmlid)
        action['domain'] = domain
        action['context'] = context
        return action

    def action_view_milk_records(self):
        return self._action_related(
            'dairy_farm.action_dairy_milk_record', [('animal_id', '=', self.id)], {'default_animal_id': self.id})

    def action_view_breeding_events(self):
        return self._action_related(
            'dairy_farm.action_dairy_breeding_event', [('animal_id', '=', self.id)], {'default_animal_id': self.id})

    def action_view_health_events(self):
        return self._action_related(
            'dairy_farm.action_dairy_health_event', [('animal_id', '=', self.id)], {'default_animal_id': self.id})

    def action_view_calves(self):
        return self._action_related(
            'dairy_farm.action_dairy_animal', [('mother_id', '=', self.id)],
            {'default_mother_id': self.id, 'active_test': False})

    def action_open_exit_wizard(self):
        action = self.env['ir.actions.act_window']._for_xml_id('dairy_farm.action_dairy_animal_exit_wizard')
        action['context'] = {'default_animal_ids': [Command.set(self.ids)]}
        return action

    def action_create_purchase_order(self):
        self.ensure_one()
        if self.source != 'purchased' or not self.vendor_id:
            raise UserError(self.env._("Set the source to Purchased and choose who it was bought from first."))
        if self.purchase_order_id:
            raise UserError(self.env._("A purchase order is already linked to this animal."))
        product = self.company_id._dairy_get_cattle_product()
        if not product:
            raise UserError(self.env._("Set a Cattle Product in Dairy Farm settings."))
        order = self.env['purchase.order'].with_company(self.company_id).create({
            'partner_id': self.vendor_id.id,
            'company_id': self.company_id.id,
            'origin': self.display_name,
            'order_line': [Command.create({
                'product_id': product.id,
                'name': self.env._("Animal %(animal)s", animal=self.display_name),
                'product_qty': 1.0,
                'price_unit': self.purchase_cost,
            })],
        })
        self.purchase_order_id = order
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'purchase.order',
            'res_id': order.id,
            'view_mode': 'form',
        }

    def action_print_history_card(self):
        return self.env.ref('dairy_farm.action_report_dairy_animal_card').report_action(self)

    # ------------------------------------------------------------------
    # Scheduled action
    # ------------------------------------------------------------------
    @api.model
    def _cron_dairy_daily(self):
        """Daily job: promote calves to heifers, raise breeding reminders and due vaccinations."""
        today = fields.Date.context_today(self)
        for company in self.env['res.company'].search([]):
            animals = self.with_company(company).search([('company_id', '=', company.id)])
            animals._dairy_promote_calves(today)
            animals._dairy_breeding_reminders(today)
            self.env['dairy.vaccine.schedule'].with_company(company)._generate_due_events(company)
            self.env['dairy.health.event'].with_company(company)._dairy_follow_up_reminders(company)

    def _dairy_promote_calves(self, today):
        for company in self.company_id:
            months = company.dairy_heifer_age_months or 12
            limit_date = today - relativedelta(months=months)
            calves = self.filtered(
                lambda a: a.company_id == company and a.state == 'calf' and a.sex == 'female'
                and a.birth_date and a.birth_date <= limit_date)
            if calves:
                calves.write({'state': 'heifer'})

    def _dairy_breeding_reminders(self, today):
        for company in self.company_id:
            lead = timedelta(days=company.dairy_reminder_lead_days or 0)
            check_days = timedelta(days=company.dairy_preg_check_days or 45)
            animals = self.filtered(
                lambda a: a.company_id == company and a.sex == 'female' and a.state in ACTIVE_STATES)
            for animal in animals:
                # Pregnancy check due after the last insemination
                if animal.last_insemination_date and not animal.is_pregnant:
                    later = animal.breeding_event_ids.filtered(
                        lambda e: e.event_type in ('pregnancy_check', 'calving', 'abortion')
                        and e.date >= animal.last_insemination_date)
                    due = animal.last_insemination_date + check_days
                    if not later and today >= due - lead:
                        animal._dairy_schedule_activity(
                            'dairy_farm.mail_activity_dairy_preg_check', due,
                            self.env._("Pregnancy check due"),
                            self.env._("Inseminated on %(date)s.", date=animal.last_insemination_date))
                if not animal.is_pregnant:
                    continue
                if animal.state == 'lactating' and animal.expected_dry_off_date \
                        and animal.expected_dry_off_date <= today + lead:
                    animal._dairy_schedule_activity(
                        'dairy_farm.mail_activity_dairy_dry_off', animal.expected_dry_off_date,
                        self.env._("Dry off due"))
                if animal.expected_calving_date and animal.expected_calving_date <= today + lead:
                    animal._dairy_schedule_activity(
                        'dairy_farm.mail_activity_dairy_calving', animal.expected_calving_date,
                        self.env._("Calving due"))
