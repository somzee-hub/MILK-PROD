from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    dairy_gestation_days = fields.Integer(
        string="Gestation Days", default=283,
        help="Days from conception to expected calving.")
    dairy_dry_off_days = fields.Integer(
        string="Dry Off Before Calving (Days)", default=60,
        help="Expected dry-off date is this many days before the expected calving date.")
    dairy_preg_check_days = fields.Integer(
        string="Pregnancy Check After Insemination (Days)", default=45,
        help="A pregnancy check reminder is raised this many days after an insemination.")
    dairy_reminder_lead_days = fields.Integer(
        string="Reminder Lead Time (Days)", default=7,
        help="Reminders for calving, dry-off and pregnancy checks are created this many days before they fall due.")
    dairy_heifer_age_months = fields.Integer(
        string="Calf Becomes Heifer At (Months)", default=12,
        help="Female calves move to Heifer status automatically at this age.")
    dairy_milk_product_id = fields.Many2one(
        'product.product', string="Milk Product", ondelete='set null',
        help="Product used on sales orders and invoices created from milk dispatches.")
    dairy_cattle_product_id = fields.Many2one(
        'product.product', string="Cattle Product", ondelete='set null',
        help="Product used on sales and purchase orders for live animals.")
    dairy_feed_product_ids = fields.Many2many(
        'product.product', 'res_company_dairy_feed_product_rel', 'company_id', 'product_id',
        string="Feed Products",
        help="Products offered first when entering feed logs and rations.")
    dairy_feed_location_id = fields.Many2one(
        'stock.location', string="Feed Store Location", ondelete='set null',
        domain="[('usage', '=', 'internal'), ('company_id', 'in', [id, False])]",
        help="Stock location that feed and medicines are taken from. Defaults to the main warehouse stock.")
    dairy_consumption_location_id = fields.Many2one(
        'stock.location', string="Feed Consumption Location", ondelete='set null',
        domain="[('usage', 'in', ('production', 'inventory')), ('company_id', 'in', [id, False])]",
        help="Location that consumed feed and medicines are moved to. Defaults to the Production location.")

    def _dairy_get_milk_product(self):
        self.ensure_one()
        return self.dairy_milk_product_id or self.env.ref('dairy_farm.product_dairy_raw_milk', raise_if_not_found=False)

    def _dairy_get_cattle_product(self):
        self.ensure_one()
        return self.dairy_cattle_product_id or self.env.ref('dairy_farm.product_dairy_cattle', raise_if_not_found=False)

    def _dairy_get_feed_location(self):
        self.ensure_one()
        if self.dairy_feed_location_id:
            return self.dairy_feed_location_id
        warehouse = self.env['stock.warehouse'].sudo().search([('company_id', '=', self.id)], limit=1)
        return warehouse.lot_stock_id

    def _dairy_get_consumption_location(self):
        self.ensure_one()
        if self.dairy_consumption_location_id:
            return self.dairy_consumption_location_id
        return self.env['stock.location'].sudo().search(
            [('usage', '=', 'production'), ('company_id', '=', self.id)], limit=1)
