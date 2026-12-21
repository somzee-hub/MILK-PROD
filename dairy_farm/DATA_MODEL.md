# Dairy Farm: Data Model Summary

`M2O` = many2one, `O2M` = one2many, `M2M` = many2many. (c) = computed, (s) = stored. Cost fields marked **[mgr]** are visible to Farm Manager and Owner only.

| Model | Purpose | Key fields | Relations |
|---|---|---|---|
| `dairy.animal` | One animal. Chatter, activities, photo | tag_number (unique per company), name, sex, species, birth_date, age (c), colour_marks, state (calf, heifer, lactating, dry, bull, sold, dead, culled), is_pregnant (c,s), lactation_number, last_calving_date, days_in_milk (c), conception_date, expected_calving_date, expected_dry_off_date (c,s), withdrawal_until (c,s), under_withdrawal (c, searchable), source, purchase_date, purchase_cost **[mgr]**, exit_date, exit_reason, sale_price **[mgr]**, gain_loss (c) **[mgr]** | breed_id → dairy.breed; shed_id → dairy.shed; mother_id, father_id → dairy.animal (sire_name for semen); vendor_id, sale_partner_id → res.partner; purchase_order_id → purchase.order; vendor_bill_id → account.move; sale_order_id, sale_order_line_id → sale; O2M: lactation_ids, breeding_event_ids, health_event_ids, milk_record_ids, calf_ids |
| `dairy.breed` | Breed master | name, species | |
| `dairy.shed` | Shed or group | name, shed_type, capacity, head_count (c), lactating_count (c) | user_id → res.users (reminders); O2M animal_ids |
| `dairy.lactation` | One lactation per calving | number, start_date (calving), end_date (dry off), total_yield, peak_yield, avg_daily_yield, days_in_milk (c) | animal_id → dairy.animal; calving_event_id → dairy.breeding.event |
| `dairy.breeding.event` | Heat, insemination, pregnancy check, calving, dry off, abortion | date, event_type, insemination_method, semen_ref, pregnancy_result, service_date, expected dates (c), calf fields | animal_id, bull_id → dairy.animal; calf_id → dairy.animal (created); lactation_id → dairy.lactation (created) |
| `dairy.health.event` | Vaccination, deworming, treatment, vet visit | name (sequence), date, event_type, state (planned, done, cancelled), reason, dose, medicine_qty, cost **[mgr]**, vet_name, follow_up_date, withdrawal_days, withdrawal_end_date (c,s) | animal_id → dairy.animal; product_id → product.product; schedule_id → dairy.vaccine.schedule; move_id → stock.move |
| `dairy.vaccine.schedule` | User-defined recurring schedule | name, event_type, dose, species, sex, min_age_months, interval_months, lead_days, withdrawal_days | product_id → product.product. Creates planned dairy.health.event + activity |
| `dairy.milk.record` | Milk per animal, date, session | date, session, litres, fat, snf, sellable (blocked during withdrawal), sellable_litres (c,s) | animal_id → dairy.animal; shed_id (c,s) → dairy.shed. Unique: animal + date + session |
| `dairy.milk.dispatch` | Bulk milk sent to a buyer | name (sequence), date, session, litres, fat, snf, rate, received_litres, rejected_litres, shortage_litres, billable_litres, amount (c,s), state, over_dispatch (c, warning) | partner_id → res.partner; rate_chart_id → dairy.rate.chart; sale_order_id → sale.order; invoice_id → account.move |
| `dairy.rate.chart` / `.line` | Fat and SNF to rate per litre | validity dates; lines: fat_min, fat_max, snf_min, snf_max, rate | partner_ids → res.partner |
| `dairy.ration` / `.line` | Ration per shed | lines: qty_per_animal, daily_qty (c), est_daily_cost (c) **[mgr]** | shed_id → dairy.shed; product_id → product.product |
| `dairy.feed.log` | Feed given, moves stock | name (sequence), date, quantity, state, unit_cost **[mgr]**, total_cost **[mgr]** | shed_id, ration_id, product_id; location_id, location_dest_id → stock.location; move_id → stock.move |
| `dairy.wastage.log` | Spoiled feed, standard scrap | date, quantity, reason, state, cost **[mgr]** | product_id; location_id; move_id → stock.move (is_scrap) |
| `dairy.report.farm.daily` | SQL view, one row per day | milk_litres, sellable_litres, dispatched_litres, animals_milked, avg_per_animal, feed_cost, feed_cost_per_litre | company_id |
| `dairy.report.milk.daily` | SQL view, one row per day and shed | same measures by shed | shed_id, company_id |
| `res.company` (extended) | Settings per company | dairy_gestation_days, dairy_dry_off_days, dairy_preg_check_days, dairy_reminder_lead_days, dairy_heifer_age_months | dairy_milk_product_id, dairy_cattle_product_id, dairy_feed_product_ids, dairy_feed_location_id, dairy_consumption_location_id |
| Wizards | `dairy.milk.entry.wizard` (+ `.line`): one screen per session. `dairy.animal.exit.wizard`: sell, cull or death | | |

**Main flows**
- Calving event → closes the open lactation → creates a new `dairy.lactation` → lactation_number + 1, state Lactating → creates the calf `dairy.animal` (mother, father or semen, breed, calf shed).
- Positive pregnancy check → conception = service date or last insemination → expected calving = conception + gestation → expected dry off = calving − dry off days.
- Done health event with withdrawal → animal.withdrawal_until → milk records in the window become not for sale; saving one as sellable is blocked.
- Dispatch → rate from chart → Sales Order (confirmed) or draft Invoice using the milk product.
- Feed log confirm → done `stock.move` store → consumption; cost = product cost × quantity → feed cost per litre in the SQL views.
- Daily scheduled action → calves to heifers, breeding reminders, vaccination due entries, health follow-ups.

**Phase 2 hooks (no breaking change needed):** new modules can add `dairy.route`/wallet linked to `res.partner`, manufacturing BoMs consuming the milk product, fodder plots feeding `product.product`, a scan field next to `tag_number`, and loan or subsidy models linked to `res.company`.
