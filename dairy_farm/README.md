<img src="static/description/ochre-logo.png" alt="Ochre" height="56"/>

# Dairy Farm Management (`dairy_farm`)

Per-animal dairy farm records for **Odoo 20 Community**. It covers the herd register, daily milk entry, breeding and calving, health and vaccination with milk withdrawal, feed through Inventory, bulk milk sales through Sales and Invoicing, cattle trading and farm reports.

- Version: 20.0.1.0.0, licence LGPL-3
- Depends on: `base`, `mail`, `product`, `uom`, `stock`, `purchase`, `sale_management`, `account` (all Community)
- Author in the manifest: `YOUR COMPANY NAME` (placeholder, edit before release)

---

## 1. Install

1. Copy the `dairy_farm` folder into your custom addons path, for example `/opt/odoo/custom-addons/dairy_farm`.
2. Make sure that path is in `addons_path` in the Odoo config file.
3. **Back up first** if this is an existing database:
   ```bash
   pg_dump -Fc -d YOUR_DB -f YOUR_DB_$(date +%F).dump
   tar czf filestore_$(date +%F).tgz ~/.local/share/Odoo/filestore/YOUR_DB
   ```
4. Install with one command:
   ```bash
   ./odoo-bin -c /etc/odoo.conf -d YOUR_DB -i dairy_farm --stop-after-init
   ```
   Or: Apps > Update Apps List > search "Dairy Farm" > Activate.
5. For a new farm, create the database with **Country: India**. Odoo then sets the currency to INR and loads the Indian chart of accounts and GST taxes. (Verified on Odoo 20: a new India database without demo data gets INR and the `in` chart.)
6. To run the tests:
   ```bash
   ./odoo-bin -c /etc/odoo.conf -d TEST_DB -i dairy_farm --test-enable --test-tags /dairy_farm --stop-after-init
   ```

**Upgrade later:** `./odoo-bin -c /etc/odoo.conf -d YOUR_DB -u dairy_farm --stop-after-init` (take the same backup first).

### Test results (this build)

| Database | Install | Tests | Errors / warnings from the module |
|---|---|---|---|
| New India database, no demo | OK | 26 of 26 passed (includes loading the sample farm) | none |
| New India database with demo data | OK | 25 of 25 passed (sample-farm test skipped, data already there) | none |
| Upgrade (`-u dairy_farm`) | OK | 26 of 26 passed | none |

The web client was also opened as Owner and as Farm Worker on the demo database. Every main screen loaded with no browser errors and no server log warnings.

---

## 2. Users and access

Set this under Settings > Users > (user) > Dairy Farm.

| Role | Can do | Cannot do |
|---|---|---|
| **Farm Worker** | Milk Entry, feed log, feed wastage, health entries. Sees animals, sheds, rations and non-cost reports. Can correct only the entries they made. | See costs, prices or profit. Add or change animals. Breeding, milk sales, settings. |
| **Farm Manager** | Everything on the farm: animals, breeding, health, feed, milk dispatch, rate charts, cattle sale and purchase. Sees costs, prices and gain or loss. Also gets Sales, Purchase and Inventory user rights. | Settings. Deleting animals, sheds and breeds. |
| **Farm Owner** | Everything a manager does, plus deleting master data and Invoicing (billing) rights. | |

**Settings page:** Odoo only lets users with Administration rights open Settings. Give the owner "Administration: Settings" as well. In a new database the admin user is already Farm Owner.

---

## 3. User guide (for the farm)

### First day set-up (owner, about 30 minutes)
1. **Dairy Farm > Configuration > Settings.** Check gestation days (283), dry off days (60), the pregnancy check day (45), and the reminder lead time (7 days). Pick your milk product, cattle product and usual feeds.
2. **Sheds and Groups.** Add your sheds, for example "Milking Shed", "Dry and Heifers", "Calves". Set a responsible person on each; reminders go to them.
3. **Breeds.** Add the breeds you keep (Gir, Sahiwal, HF Cross, Murrah).
4. **Animals.** Add each animal with its tag number, breed, date of birth, status and shed. For cows already in milk, enter the lactation number and last calving date.
5. **Vaccination Schedules.** Add the vaccines and deworming your vet advises, with the age for the first dose and how often to repeat. The module gives no medical advice. The demo schedules are examples only.
6. **Rations.** For each shed, list the feeds and kg per animal per day.
7. **Rate Charts.** Enter your buyer's fat (and SNF if used) rate chart.
8. **Opening stock.** Enter feed and medicine stock in Inventory.

### Every day
- **Milk Entry (Daily Work > Milk Entry).** Pick the date and Morning or Evening. Every lactating animal is listed on one screen. Type the litres (and fat if you test it) and press Save. Red rows are animals under milk withdrawal; their milk is saved as not for sale. Opening the same session again shows what was saved, so you can correct it.
- **Feed.** Open the shed's ration and press **Create Today's Feed Log**, adjust the quantities if needed, then press **Confirm**. The feed is taken out of stock.
- **Feed Wastage.** If feed spoils, add a line with the reason and press **Write Off**. It goes to scrap in Inventory.
- **Health Entry.** Record any treatment. Enter the **Milk Withdrawal (Days)** from the medicine label or the vet. Until that date, the animal shows a red "Milk withdrawal" badge, and its milk cannot be marked for sale.
- **Milk Dispatch (manager).** Enter the buyer, litres, fat and SNF. The rate fills in from the rate chart. Press **Confirm Dispatch**. If you send more milk than was recorded as sellable that day, a yellow warning appears; you can still save. When the buyer reports received or rejected litres, enter them. Press **Create Sales Order** (or **Create Invoice**) to bill.

### Breeding (manager)
- Record **Heat**, **Insemination** (semen code or farm bull) and **Pregnancy Check** (positive or negative).
- A positive check sets the **expected calving** and **expected dry off** dates.
- **Calving:** enter the calf's tag number. The calf is added to the herd with mother and father, the cow's lactation number goes up by one, and she becomes Lactating.
- **Dry Off:** the cow becomes Dry and her lactation closes.
- Reminders appear automatically every day for pregnancy checks, dry offs and calvings that are due.

### Buying and selling animals (manager)
- **Bought:** set Source to Purchased, choose the seller and cost. Press **Create Purchase Order** if you want the purchase in Odoo, or link the vendor bill.
- **Sold, culled or died:** press **Sell / Cull / Death** on the animal. For a sale, choose the buyer and price; a sales order is created and the gain or loss is shown.

### Reports
Dairy Farm > Reports: Milk per Day, Average Yield per Animal, Herd Status (lactating, dry, pregnant), Milk Analysis (by animal, shed, date, session), Feed Cost per Litre, Milk and Feed by Shed, Upcoming Calvings and Dry Offs, Overdue Vaccinations, and Animals Under Withdrawal. Print the **History Card** from any animal.

---

## 4. Demo data

**Database created without demo data (for example an Odoo.sh production or trial database):** go to Dairy Farm > Configuration > Settings > Sample Data and click **Load Sample Farm Data** (administrators only, and only while the farm has no animals). This loads the same sample farm in INR.

**Database created with demo data:** the sample farm loads automatically on install.

The sample farm has: company "Breedence Dairy (OPC) Pvt Ltd" in Vidisha (demo only), 2 sheds, 14 animals across all statuses (2 calves created by recorded calvings), 5 days of milk, breeding and health events, a mastitis treatment under withdrawal, 2 buyers, a rate chart, rations, feed logs, wastage and dispatches (one already billed). Demo users: `farmworker` / `farmworker` and `farmmanager` / `farmmanager`.

On a demo database, Odoo's own accounting demo loads its generic chart in USD before the Indian chart is available, so amounts show in USD there. A real database created with country India uses INR.

---

## 5. Not included

| Item | Why | Phase 2 path |
|---|---|---|
| Asset depreciation of animals | `account_asset` is Enterprise | Gain or loss on sale is shown against purchase cost |
| Quality checks on milk | `quality` is Enterprise | Fat, SNF, received and rejected litres are tracked on each dispatch |
| Barcode, RFID or QR scanning | `barcode` is Enterprise; hardware not in scope | `tag_number` is a unique indexed field, so a scan field can be added without model changes |
| Payroll, attendance | Not needed | |
| GST returns | Handled by the CA using standard Odoo Indian localisation | |
| Separate gestation for buffaloes | One gestation setting per company was asked for | Can be added as a field per breed |
| Undo of a calving or dry off when the event is deleted | Kept simple; the calf blocks deletion | Correct the animal by hand |
| Hindi translation | Phase 2 | All strings use `env._()`, so a `hi_IN.po` can be exported |
| Dairy products (paneer, ghee, curd), delivery routes and wallet, fodder cultivation, loans and subsidy | Phase 2 | Models are separate, so they can be added as new modules without changes here |

---

## 6. Notes for developers

- Odoo 20 conventions used: `ir.access.csv` (replaces `ir.model.access` and `ir.rule`), `res.groups.privilege`, `models.Constraint`, `<list>`, `invisible=`/`readonly=` expressions, `<chatter/>`, Material Symbols icons, `_table_sql` for report views, stock scrap as a `stock.move` with `is_scrap` (the `stock.scrap` model no longer exists in 20).
- Stock moves for feed and medicine are created as superuser so workers can record consumption without Inventory rights. Company checks still apply.
- The daily scheduled action is "Dairy Farm: daily reminders and vaccination due list".
- See `DATA_MODEL.md` for the models and relations.
