from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.convert import convert_file


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    dairy_gestation_days = fields.Integer(related='company_id.dairy_gestation_days', readonly=False)
    dairy_dry_off_days = fields.Integer(related='company_id.dairy_dry_off_days', readonly=False)
    dairy_preg_check_days = fields.Integer(related='company_id.dairy_preg_check_days', readonly=False)
    dairy_reminder_lead_days = fields.Integer(related='company_id.dairy_reminder_lead_days', readonly=False)
    dairy_heifer_age_months = fields.Integer(related='company_id.dairy_heifer_age_months', readonly=False)
    dairy_milk_product_id = fields.Many2one(related='company_id.dairy_milk_product_id', readonly=False)
    dairy_cattle_product_id = fields.Many2one(related='company_id.dairy_cattle_product_id', readonly=False)
    dairy_feed_product_ids = fields.Many2many(related='company_id.dairy_feed_product_ids', readonly=False)
    dairy_feed_location_id = fields.Many2one(related='company_id.dairy_feed_location_id', readonly=False)
    dairy_consumption_location_id = fields.Many2one(related='company_id.dairy_consumption_location_id', readonly=False)
    dairy_can_load_sample = fields.Boolean(compute='_compute_dairy_can_load_sample')

    @api.depends('company_id')
    def _compute_dairy_can_load_sample(self):
        has_animals = bool(self.env['dairy.animal'].sudo().with_context(active_test=False).search_count([], limit=1))
        for settings in self:
            settings.dairy_can_load_sample = not has_animals

    def action_dairy_load_sample_data(self):
        """Load the module's sample farm into a database created without demo data."""
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(self.env._("Only administrators can load sample data."))
        if self.env['dairy.animal'].sudo().with_context(active_test=False).search_count([], limit=1):
            raise UserError(self.env._(
                "Sample data can only be loaded into a farm that has no animals yet."))
        convert_file(self.env(su=True), 'dairy_farm', 'demo/dairy_demo.xml', idref={}, mode='init', noupdate=True)
        return {'type': 'ir.actions.client', 'tag': 'reload'}
