from datetime import timedelta

from dateutil.relativedelta import relativedelta
from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger


class DairyTestCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env['dairy.animal'])
        cls.company = cls.env.company
        cls.company.write({
            'dairy_gestation_days': 283,
            'dairy_dry_off_days': 60,
            'dairy_preg_check_days': 45,
            'dairy_reminder_lead_days': 7,
            'dairy_heifer_age_months': 12,
        })
        cls.Animal = cls.env['dairy.animal']
        cls.breed = cls.env['dairy.breed'].create({'name': 'Test Breed', 'species': 'cow'})
        cls.shed = cls.env['dairy.shed'].create({'name': 'Test Milking Shed', 'shed_type': 'milking', 'capacity': 20})
        cls.calf_shed = cls.env['dairy.shed'].create({'name': 'Test Calf Shed', 'shed_type': 'calf'})
        cls.bull = cls.Animal.create({
            'tag_number': 'T-BULL', 'name': 'Test Bull', 'sex': 'male', 'state': 'bull',
            'birth_date': cls.today - relativedelta(years=4), 'breed_id': cls.breed.id, 'shed_id': cls.shed.id,
        })
        cls.cow = cls.Animal.create({
            'tag_number': 'T-COW1', 'name': 'Test Cow', 'sex': 'female', 'state': 'lactating',
            'lactation_number': 1, 'last_calving_date': cls.today - timedelta(days=200),
            'birth_date': cls.today - relativedelta(years=5), 'breed_id': cls.breed.id, 'shed_id': cls.shed.id,
        })
        cls.cow2 = cls.Animal.create({
            'tag_number': 'T-COW2', 'sex': 'female', 'state': 'lactating', 'lactation_number': 2,
            'birth_date': cls.today - relativedelta(years=6), 'shed_id': cls.shed.id,
        })
        cls.heifer = cls.Animal.create({
            'tag_number': 'T-HEIFER', 'sex': 'female', 'state': 'heifer',
            'birth_date': cls.today - relativedelta(months=20), 'breed_id': cls.breed.id, 'shed_id': cls.shed.id,
        })
        cls.customer = cls.env['res.partner'].create({'name': 'Test Milk Aggregator', 'is_company': True})

    def _breeding(self, animal, days_ago, event_type, **values):
        return self.env['dairy.breeding.event'].create({
            'animal_id': animal.id,
            'date': self.today - timedelta(days=days_ago),
            'event_type': event_type,
            **values,
        })

    def _milk(self, animal, days_ago, litres, session='morning', **values):
        return self.env['dairy.milk.record'].create({
            'animal_id': animal.id,
            'date': self.today - timedelta(days=days_ago),
            'session': session,
            'litres': litres,
            **values,
        })


@tagged('post_install', '-at_install')
class TestDairyBreeding(DairyTestCommon):

    def test_calving_creates_calf_and_updates_mother(self):
        self._breeding(self.cow, 300, 'insemination', bull_id=self.bull.id, semen_ref='SEMEN-001')
        self._breeding(self.cow, 250, 'pregnancy_check', pregnancy_result='positive')
        self.assertTrue(self.cow.is_pregnant)

        calving = self._breeding(
            self.cow, 0, 'calving', calf_tag_number='T-CALF1', calf_name='Little', calf_sex='female')

        calf = calving.calf_id
        self.assertTrue(calf, "Calving should register the calf")
        self.assertEqual(calf.tag_number, 'T-CALF1')
        self.assertEqual(calf.mother_id, self.cow)
        self.assertEqual(calf.father_id, self.bull)
        self.assertEqual(calf.sire_name, 'SEMEN-001')
        self.assertEqual(calf.state, 'calf')
        self.assertEqual(calf.birth_date, self.today)
        self.assertEqual(calf.breed_id, self.breed)
        self.assertEqual(calf.shed_id, self.calf_shed, "Calves go to the calf shed when one exists")

        self.assertEqual(self.cow.lactation_number, 2)
        self.assertEqual(self.cow.state, 'lactating')
        self.assertEqual(self.cow.last_calving_date, self.today)
        self.assertFalse(self.cow.is_pregnant, "Calving ends the pregnancy")
        self.assertFalse(self.cow.expected_calving_date)
        self.assertEqual(calving.lactation_id.number, 2)
        self.assertEqual(calving.lactation_id.start_date, self.today)
        self.assertEqual(self.cow.days_in_milk, 0)
        self.assertEqual(self.cow.calf_count, 1)

    def test_heifer_first_calving_and_dry_off(self):
        self._breeding(self.heifer, 290, 'insemination', semen_ref='SEMEN-H')
        self._breeding(self.heifer, 5, 'calving', create_calf=False)
        self.assertEqual(self.heifer.state, 'lactating')
        self.assertEqual(self.heifer.lactation_number, 1)
        lactation = self.heifer.current_lactation_id
        self.assertEqual(lactation.number, 1)
        self.assertFalse(lactation.end_date)

        self._breeding(self.heifer, 0, 'dry_off')
        self.assertEqual(self.heifer.state, 'dry')
        self.assertEqual(lactation.end_date, self.today)

    def test_calving_needs_calf_tag(self):
        with self.assertRaises(ValidationError):
            self._breeding(self.cow, 0, 'calving', create_calf=True)

    def test_dead_calf_not_registered(self):
        calving = self._breeding(self.cow, 0, 'calving', calf_alive=False)
        self.assertFalse(calving.calf_id)
        self.assertEqual(self.cow.lactation_number, 2)

    def test_expected_calving_date(self):
        insemination_date = self.today - timedelta(days=50)
        self._breeding(self.cow, 50, 'insemination', semen_ref='SEMEN-002')
        self.assertFalse(self.cow.is_pregnant)
        self.assertFalse(self.cow.expected_calving_date)

        check = self._breeding(self.cow, 5, 'pregnancy_check', pregnancy_result='positive')
        expected = insemination_date + timedelta(days=283)
        self.assertTrue(self.cow.is_pregnant)
        self.assertEqual(self.cow.conception_date, insemination_date)
        self.assertEqual(self.cow.expected_calving_date, expected)
        self.assertEqual(self.cow.expected_dry_off_date, expected - timedelta(days=60))
        self.assertEqual(check.expected_calving_date, expected)

        # Settings change flows through to the animal
        self.company.dairy_gestation_days = 280
        self.company.dairy_dry_off_days = 45
        self.assertEqual(self.cow.expected_calving_date, insemination_date + timedelta(days=280))
        self.assertEqual(self.cow.expected_dry_off_date, insemination_date + timedelta(days=280 - 45))

        # An explicit service date wins over the last insemination
        check.service_date = self.today - timedelta(days=40)
        self.assertEqual(self.cow.expected_calving_date, self.today - timedelta(days=40) + timedelta(days=280))

        # A later negative check clears the pregnancy
        self._breeding(self.cow, 0, 'pregnancy_check', pregnancy_result='negative')
        self.assertFalse(self.cow.is_pregnant)
        self.assertFalse(self.cow.expected_calving_date)

    def test_breeding_reminders(self):
        self._breeding(self.heifer, 45, 'insemination', semen_ref='SEMEN-003')
        self.Animal._cron_dairy_daily()
        preg_type = self.env.ref('dairy_farm.mail_activity_dairy_preg_check')
        activities = self.heifer.activity_ids.filtered(lambda a: a.activity_type_id == preg_type)
        self.assertEqual(len(activities), 1)
        self.assertEqual(activities.date_deadline, self.today)
        # Running again does not duplicate
        self.Animal._cron_dairy_daily()
        self.assertEqual(len(self.heifer.activity_ids.filtered(lambda a: a.activity_type_id == preg_type)), 1)

        # Pregnant lactating cow close to dry off and calving
        self._breeding(self.cow, 280, 'insemination', semen_ref='SEMEN-004')
        self._breeding(self.cow, 230, 'pregnancy_check', pregnancy_result='positive')
        self.assertEqual(self.cow.expected_calving_date, self.today + timedelta(days=3))
        self.Animal._cron_dairy_daily()
        types = self.cow.activity_ids.activity_type_id
        self.assertIn(self.env.ref('dairy_farm.mail_activity_dairy_dry_off'), types)
        self.assertIn(self.env.ref('dairy_farm.mail_activity_dairy_calving'), types)

    def test_calf_promoted_to_heifer(self):
        calf = self.Animal.create({
            'tag_number': 'T-OLD-CALF', 'sex': 'female', 'state': 'calf',
            'birth_date': self.today - relativedelta(months=13),
        })
        young = self.Animal.create({
            'tag_number': 'T-YOUNG-CALF', 'sex': 'female', 'state': 'calf',
            'birth_date': self.today - relativedelta(months=3),
        })
        self.Animal._cron_dairy_daily()
        self.assertEqual(calf.state, 'heifer')
        self.assertEqual(young.state, 'calf')


@tagged('post_install', '-at_install')
class TestDairyHealthMilk(DairyTestCommon):

    def test_withdrawal_flags_animal_and_blocks_sale(self):
        earlier = self._milk(self.cow, 0, 8.0)
        self.assertTrue(earlier.sellable)

        event = self.env['dairy.health.event'].create({
            'animal_id': self.cow.id,
            'date': self.today,
            'event_type': 'treatment',
            'reason': 'Mastitis',
            'withdrawal_days': 5,
        })
        self.assertEqual(event.withdrawal_end_date, self.today + timedelta(days=5))
        self.assertTrue(self.cow.under_withdrawal)
        self.assertEqual(self.cow.withdrawal_until, self.today + timedelta(days=5))
        self.assertIn(self.cow, self.Animal.search([('under_withdrawal', '=', True)]))
        self.assertFalse(earlier.sellable, "Milk already recorded inside the window becomes not for sale")

        evening = self._milk(self.cow, 0, 7.0, session='evening')
        self.assertFalse(evening.sellable, "New milk defaults to not for sale during withdrawal")
        self.assertTrue(evening.under_withdrawal)
        self.assertEqual(evening.sellable_litres, 0.0)

        with self.assertRaises(ValidationError):
            evening.sellable = True
        with self.assertRaises(ValidationError):
            self._milk(self.cow, -1, 6.0, sellable=True)

    def test_withdrawal_over(self):
        self.env['dairy.health.event'].create({
            'animal_id': self.cow.id,
            'date': self.today - timedelta(days=10),
            'event_type': 'treatment',
            'withdrawal_days': 5,
        })
        self.assertFalse(self.cow.under_withdrawal)
        record = self._milk(self.cow, 0, 9.0, sellable=True)
        self.assertTrue(record.sellable)

    def test_planned_event_does_not_start_withdrawal(self):
        event = self.env['dairy.health.event'].create({
            'animal_id': self.cow.id,
            'date': self.today,
            'event_type': 'vaccination',
            'state': 'planned',
            'withdrawal_days': 3,
        })
        self.assertFalse(self.cow.under_withdrawal)
        event.action_done()
        self.assertEqual(event.state, 'done')
        self.assertTrue(self.cow.under_withdrawal)

    def test_milk_totals_and_lactation_yield(self):
        # Dates far in the past keep this test clear of any demo data
        calving = self._breeding(self.heifer, 420, 'calving', create_calf=False)
        self._breeding(self.heifer, 400, 'dry_off')
        self._milk(self.heifer, 413, 6.0, 'morning')
        self._milk(self.heifer, 413, 4.0, 'evening')
        self._milk(self.heifer, 412, 7.0, 'morning')
        self._milk(self.heifer, 412, 5.5, 'evening')
        self._milk(self.heifer, 411, 8.0, 'morning')
        lactation = calving.lactation_id
        self.assertEqual(lactation.end_date, self.today - timedelta(days=400))
        self.assertEqual(lactation.days_in_milk, 20)
        self.assertAlmostEqual(lactation.total_yield, 30.5)
        self.assertAlmostEqual(lactation.peak_yield, 12.5)
        self.assertEqual(lactation.milked_days, 3)
        self.assertAlmostEqual(lactation.avg_daily_yield, 30.5 / 3, places=2)
        self.assertAlmostEqual(self.heifer.current_lactation_yield, 30.5)
        self.assertAlmostEqual(self.heifer.peak_yield, 12.5)
        self.assertEqual(self.heifer.milk_count, 5)

        # Farm total for a day across animals
        self._milk(self.cow, 413, 10.0, 'morning')
        day = self.env['dairy.report.farm.daily'].search([('date', '=', self.today - timedelta(days=413))])
        self.assertEqual(len(day), 1)
        self.assertAlmostEqual(day.milk_litres, 20.0)
        self.assertEqual(day.animals_milked, 2)
        self.assertAlmostEqual(day.avg_per_animal, 10.0)

    def test_duplicate_session_blocked(self):
        self._milk(self.cow, 0, 5.0)
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self._milk(self.cow, 0, 6.0)

    def test_milk_entry_wizard(self):
        self.env['dairy.health.event'].create({
            'animal_id': self.cow2.id, 'date': self.today, 'event_type': 'treatment', 'withdrawal_days': 3,
        })
        wizard_form = Form(self.env['dairy.milk.entry.wizard'])
        wizard_form.date = self.today
        wizard_form.session = 'evening'
        wizard_form.shed_id = self.shed
        self.assertEqual(len(wizard_form.line_ids), 2, "Both lactating cows in the shed are listed")
        for index in range(len(wizard_form.line_ids)):
            with wizard_form.line_ids.edit(index) as line:
                line.litres = 9.0 if line.animal_id == self.cow else 4.0
        wizard = wizard_form.save()
        self.assertAlmostEqual(wizard.total_litres, 13.0)
        wizard.action_save()
        records = self.env['dairy.milk.record'].search([('date', '=', self.today), ('session', '=', 'evening')])
        self.assertEqual(len(records), 2)
        by_animal = {r.animal_id: r for r in records}
        self.assertTrue(by_animal[self.cow].sellable)
        self.assertFalse(by_animal[self.cow2].sellable, "Withdrawal animal saved as not for sale")

        # Reopening the session loads the saved values for correction
        wizard_form = Form(self.env['dairy.milk.entry.wizard'])
        wizard_form.session = 'evening'
        wizard_form.shed_id = self.shed
        loaded = {}
        for index in range(len(wizard_form.line_ids)):
            with wizard_form.line_ids.edit(index) as line:
                loaded[line.animal_id] = line.litres
        self.assertEqual(loaded[self.cow], 9.0)

    def test_vaccination_schedule_generation(self):
        product = self.env['product.product'].create({'name': 'Test Vaccine', 'type': 'consu'})
        schedule = self.env['dairy.vaccine.schedule'].create({
            'name': 'Test Vaccine Schedule', 'event_type': 'vaccination', 'product_id': product.id,
            'min_age_months': 4, 'interval_months': 6, 'sex': 'female', 'withdrawal_days': 0,
        })
        created = schedule._generate_due_events()
        ours = created.filtered(lambda e: e.animal_id.tag_number.startswith('T-'))
        self.assertEqual(set(ours.animal_id.ids), {self.cow.id, self.cow2.id, self.heifer.id},
                         "Females only, the bull is skipped")
        self.assertTrue(all(event.state == 'planned' and event.date == self.today for event in ours))
        self.assertTrue(all(event.activity_ids for event in ours))
        self.assertFalse(schedule._generate_due_events(), "No duplicates while planned entries are open")
        created.action_done()
        self.assertFalse(schedule._generate_due_events(), "Next dose is six months away")


@tagged('post_install', '-at_install')
class TestDairySalesFeed(DairyTestCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chart = cls.env['dairy.rate.chart'].create({
            'name': 'Test Rate Chart',
            'partner_ids': [(6, 0, cls.customer.ids)],
            'line_ids': [
                (0, 0, {'sequence': 1, 'fat_min': 0.0, 'fat_max': 3.99, 'rate': 40.0}),
                (0, 0, {'sequence': 2, 'fat_min': 4.0, 'fat_max': 4.49, 'rate': 44.0}),
                (0, 0, {'sequence': 3, 'fat_min': 4.5, 'fat_max': 9.0, 'rate': 50.0}),
            ],
        })

    def test_dispatch_rate_warning_and_sale_order(self):
        self._milk(self.cow, 0, 12.0)
        self._milk(self.cow2, 0, 8.0)
        dispatch = self.env['dairy.milk.dispatch'].create({
            'partner_id': self.customer.id, 'date': self.today, 'session': 'day', 'litres': 15.0, 'fat': 4.2,
        })
        self.assertEqual(dispatch.rate_chart_id, self.chart)
        self.assertEqual(dispatch.rate, 44.0)
        self.assertAlmostEqual(dispatch.sellable_available, 20.0)
        self.assertFalse(dispatch.over_dispatch)

        dispatch.litres = 25.0
        self.assertTrue(dispatch.over_dispatch, "Warn when more is dispatched than sellable milk recorded")
        dispatch.action_confirm()
        self.assertEqual(dispatch.state, 'confirmed', "The warning does not block confirmation")

        dispatch.write({'received_litres': 24.0, 'rejected_litres': 2.0})
        self.assertAlmostEqual(dispatch.shortage_litres, 1.0)
        self.assertAlmostEqual(dispatch.billable_litres, 22.0)
        self.assertAlmostEqual(dispatch.amount, 22.0 * 44.0)

        dispatch.action_create_sale_order()
        order = dispatch.sale_order_id
        self.assertEqual(dispatch.state, 'billed')
        self.assertEqual(order.state, 'sale')
        self.assertEqual(order.partner_id, self.customer)
        self.assertEqual(order.order_line.product_id, self.company._dairy_get_milk_product())
        self.assertAlmostEqual(order.order_line.product_uom_qty, 22.0)
        self.assertAlmostEqual(order.order_line.price_unit, 44.0)

    def test_withdrawal_milk_not_counted_as_sellable(self):
        self.env['dairy.health.event'].create({
            'animal_id': self.cow2.id, 'date': self.today, 'event_type': 'treatment', 'withdrawal_days': 2,
        })
        self._milk(self.cow, 0, 12.0)
        self._milk(self.cow2, 0, 8.0)
        dispatch = self.env['dairy.milk.dispatch'].create({
            'partner_id': self.customer.id, 'date': self.today, 'litres': 15.0, 'fat': 4.6,
        })
        self.assertAlmostEqual(dispatch.sellable_available, 12.0)
        self.assertTrue(dispatch.over_dispatch)
        self.assertEqual(dispatch.rate, 50.0)

    def test_dispatch_invoice(self):
        dispatch = self.env['dairy.milk.dispatch'].create({
            'partner_id': self.customer.id, 'date': self.today, 'litres': 10.0, 'fat': 3.5,
        })
        dispatch.action_confirm()
        dispatch.action_create_invoice()
        invoice = dispatch.invoice_id
        self.assertEqual(invoice.move_type, 'out_invoice')
        self.assertEqual(invoice.state, 'draft')
        self.assertAlmostEqual(invoice.invoice_line_ids.quantity, 10.0)
        self.assertAlmostEqual(invoice.invoice_line_ids.price_unit, 40.0)

    def test_feed_cost_per_litre_and_stock(self):
        feed = self.env['product.product'].create({
            'name': 'Test Concentrate', 'type': 'consu', 'is_storable': True,
            'uom_id': self.env.ref('uom.product_uom_kgm').id, 'standard_price': 20.0,
        })
        stock_location = self.company._dairy_get_feed_location()
        self.env['stock.quant']._update_available_quantity(feed, stock_location, 100.0)
        self._milk(self.cow, 400, 30.0, 'morning')
        self._milk(self.cow2, 400, 20.0, 'evening')
        log = self.env['dairy.feed.log'].create({
            'date': self.today - timedelta(days=400), 'shed_id': self.shed.id,
            'product_id': feed.id, 'quantity': 10.0,
        })
        self.assertEqual(log.location_id, stock_location)
        self.assertTrue(log.location_dest_id)
        log.action_confirm()
        self.assertEqual(log.state, 'done')
        self.assertEqual(log.move_id.state, 'done')
        self.assertAlmostEqual(log.total_cost, 200.0)
        self.assertAlmostEqual(feed.with_context(location=stock_location.id).qty_available, 90.0)

        day = self.today - timedelta(days=400)
        farm = self.env['dairy.report.farm.daily'].search([('date', '=', day)])
        self.assertAlmostEqual(farm.feed_cost, 200.0)
        self.assertAlmostEqual(farm.milk_litres, 50.0)
        self.assertAlmostEqual(farm.feed_cost_per_litre, 4.0)
        shed_row = self.env['dairy.report.milk.daily'].search([('date', '=', day), ('shed_id', '=', self.shed.id)])
        self.assertAlmostEqual(shed_row.feed_cost_per_litre, 4.0)

    def test_ration_and_wastage(self):
        feed = self.env['product.product'].create({
            'name': 'Test Green Fodder', 'type': 'consu', 'is_storable': True,
            'uom_id': self.env.ref('uom.product_uom_kgm').id, 'standard_price': 3.0,
        })
        ration = self.env['dairy.ration'].create({
            'name': 'Test Ration', 'shed_id': self.shed.id,
            'line_ids': [(0, 0, {'product_id': feed.id, 'qty_per_animal': 25.0})],
        })
        head_count = self.shed.head_count
        self.assertEqual(head_count, 4)
        self.assertAlmostEqual(ration.line_ids.daily_qty, 100.0)
        self.assertAlmostEqual(ration.est_daily_cost, 300.0)
        action = ration.action_create_feed_logs()
        logs = self.env['dairy.feed.log'].search(action['domain'])
        self.assertEqual(len(logs), 1)
        self.assertAlmostEqual(logs.quantity, 100.0)

        wastage = self.env['dairy.wastage.log'].create({'product_id': feed.id, 'quantity': 15.0, 'reason': 'rain'})
        wastage.action_confirm()
        self.assertEqual(wastage.state, 'done')
        self.assertTrue(wastage.move_id.is_scrap)
        self.assertEqual(wastage.move_id.location_dest_id, self.company.scrap_location_id)
        self.assertAlmostEqual(wastage.cost, 45.0)

    def test_sell_animal_gain_loss(self):
        bought = self.Animal.create({
            'tag_number': 'T-BOUGHT', 'sex': 'female', 'state': 'dry', 'source': 'purchased',
            'purchase_cost': 40000.0, 'vendor_id': self.customer.id,
        })
        wizard = self.env['dairy.animal.exit.wizard'].with_context(
            active_model='dairy.animal', active_ids=bought.ids).create({
                'exit_type': 'sold', 'partner_id': self.customer.id, 'price': 25000.0, 'reason': 'Low yield',
            })
        self.assertEqual(wizard.animal_ids, bought)
        wizard.action_apply()
        self.assertEqual(bought.state, 'sold')
        self.assertEqual(bought.exit_date, self.today)
        self.assertAlmostEqual(bought.sale_price, 25000.0)
        self.assertAlmostEqual(bought.gain_loss, -15000.0)
        self.assertTrue(bought.sale_order_id)
        self.assertEqual(bought.sale_order_line_id.order_id, bought.sale_order_id)
        self.assertAlmostEqual(bought.sale_order_line_id.price_unit, 25000.0)

        born = self.Animal.create({'tag_number': 'T-BORN', 'sex': 'male', 'state': 'calf'})
        self.env['dairy.animal.exit.wizard'].create({
            'animal_ids': [(6, 0, born.ids)], 'exit_type': 'sold', 'partner_id': self.customer.id,
            'price': 8000.0, 'create_sale_order': False,
        }).action_apply()
        self.assertAlmostEqual(born.gain_loss, 8000.0)
        self.assertFalse(born.sale_order_id)

    def test_purchase_order_from_animal(self):
        vendor = self.env['res.partner'].create({'name': 'Test Cattle Seller'})
        bought = self.Animal.create({
            'tag_number': 'T-PO', 'sex': 'female', 'state': 'heifer', 'source': 'purchased',
            'vendor_id': vendor.id, 'purchase_cost': 35000.0,
        })
        bought.action_create_purchase_order()
        self.assertEqual(bought.purchase_order_id.partner_id, vendor)
        self.assertAlmostEqual(bought.purchase_order_id.amount_untaxed, 35000.0)

    def test_history_card_report_renders(self):
        self._breeding(self.cow, 0, 'calving', calf_tag_number='T-CARD-CALF')
        html, _report_type = self.env['ir.actions.report']._render_qweb_html(
            'dairy_farm.report_dairy_animal_card', self.cow.ids)
        self.assertIn(b'T-COW1', html)
        self.assertIn(self.company.name.encode(), html)
        self.assertIn(b'T-CARD-CALF', html)


@tagged('post_install', '-at_install')
class TestDairySecurity(DairyTestCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.worker = new_test_user(cls.env, login='dairy_test_worker', groups='dairy_farm.group_dairy_worker')
        cls.worker2 = new_test_user(cls.env, login='dairy_test_worker2', groups='dairy_farm.group_dairy_worker')
        cls.manager = new_test_user(cls.env, login='dairy_test_manager', groups='dairy_farm.group_dairy_manager')
        cls.owner = new_test_user(cls.env, login='dairy_test_owner', groups='dairy_farm.group_dairy_owner')
        cls.cow.sudo().purchase_cost = 50000.0

    def test_worker_daily_entry(self):
        record = self.env['dairy.milk.record'].with_user(self.worker).create({
            'animal_id': self.cow.id, 'date': self.today, 'session': 'morning', 'litres': 8.0,
        })
        record.litres = 8.5
        self.env['dairy.health.event'].with_user(self.worker).create({
            'animal_id': self.cow.id, 'event_type': 'deworming', 'reason': 'Routine',
        })
        feed = self.env['product.product'].create({'name': 'Worker Feed', 'type': 'consu', 'is_storable': True})
        log = self.env['dairy.feed.log'].with_user(self.worker).create({'product_id': feed.id, 'quantity': 5.0})
        log.action_confirm()
        self.assertEqual(log.state, 'done')
        self.assertTrue(log.sudo().move_id)

        # Another worker cannot change or delete it
        with self.assertRaises(AccessError):
            record.with_user(self.worker2).write({'litres': 1.0})
        with self.assertRaises(AccessError):
            record.with_user(self.worker2).unlink()

    def test_worker_restrictions(self):
        cow = self.cow.with_user(self.worker)
        self.assertEqual(cow.tag_number, 'T-COW1', "Workers can read animals")
        with self.assertRaises(AccessError):
            cow.read(['purchase_cost'])
        with self.assertRaises(AccessError):
            self.Animal.with_user(self.worker).create({'tag_number': 'T-WORKER'})
        with self.assertRaises(AccessError):
            self.env['dairy.milk.dispatch'].with_user(self.worker).create({
                'partner_id': self.customer.id, 'litres': 10.0,
            })
        with self.assertRaises(AccessError):
            self.env['dairy.breeding.event'].with_user(self.worker).create({
                'animal_id': self.cow.id, 'event_type': 'heat',
            })

        arch = self.Animal.with_user(self.worker).get_views([(False, 'form')])['views']['form']['arch']
        self.assertNotIn('purchase_cost', arch)
        self.assertNotIn('gain_loss', arch)
        arch = self.Animal.with_user(self.worker).get_views([(False, 'list')])['views']['list']['arch']
        self.assertIn('tag_number', arch)

    def test_manager_and_owner(self):
        cow = self.cow.with_user(self.manager)
        self.assertEqual(cow.purchase_cost, 50000.0)
        dispatch = self.env['dairy.milk.dispatch'].with_user(self.manager).create({
            'partner_id': self.customer.id, 'litres': 10.0, 'fat': 4.0,
        })
        dispatch.action_confirm()
        self.env['dairy.breeding.event'].with_user(self.manager).create({
            'animal_id': self.cow.id, 'event_type': 'heat',
        })
        arch = self.Animal.with_user(self.manager).get_views([(False, 'form')])['views']['form']['arch']
        self.assertIn('purchase_cost', arch)
        with self.assertRaises(AccessError):
            self.Animal.with_user(self.manager).browse(self.heifer.id).unlink()
        spare = self.Animal.create({'tag_number': 'T-SPARE', 'state': 'calf'})
        spare.with_user(self.owner).unlink()
        self.assertFalse(spare.exists())


@tagged('post_install', '-at_install')
class TestDairySampleData(TransactionCase):

    def test_load_sample_data(self):
        Animal = self.env['dairy.animal'].with_context(active_test=False)
        if Animal.search_count([]):
            self.skipTest("Database already has animals (demo data installed)")
        settings = self.env['res.config.settings'].create({})
        self.assertTrue(settings.dairy_can_load_sample)
        settings.action_dairy_load_sample_data()
        self.assertEqual(Animal.search_count([]), 14)
        self.assertEqual(self.env['dairy.shed'].search_count([]), 2)
        self.assertTrue(self.env['dairy.milk.record'].search_count([]) >= 60)
        self.assertEqual(self.env.ref('dairy_farm.animal_102').lactation_number, 2)
        self.assertTrue(self.env.ref('dairy_farm.dispatch_demo_3').sale_order_id)
        with self.assertRaises(UserError):
            self.env['res.config.settings'].create({}).action_dairy_load_sample_data()
