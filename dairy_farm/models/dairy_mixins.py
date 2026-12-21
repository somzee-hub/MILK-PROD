from odoo import Command, models
from odoo.exceptions import UserError


class DairyStockMixin(models.AbstractModel):
    _name = 'dairy.stock.mixin'
    _description = "Dairy Stock Helper"

    def _dairy_create_done_move(self, product, quantity, location, location_dest, reference, scrap=False):
        """Create and validate one stock move so Inventory stays accurate.

        Runs as superuser because farm workers record consumption without
        holding Inventory rights. Company consistency is still checked.
        """
        self.ensure_one()
        company = self.company_id or self.env.company
        if not location or not location_dest:
            raise UserError(self.env._(
                "Set the feed store and consumption locations in Dairy Farm settings before confirming."))
        if product.type != 'consu':
            return self.env['stock.move']
        move = self.env['stock.move'].sudo().with_company(company).create({
            'product_id': product.id,
            'uom_id': product.uom_id.id,
            'product_uom_qty': quantity,
            'company_id': company.id,
            'location_id': location.id,
            'location_dest_id': location_dest.id,
            'origin': reference,
            'reference': reference,
            'state': 'confirmed',
            'picked': True,
            'move_line_ids': [Command.create({
                'product_id': product.id,
                'uom_id': product.uom_id.id,
                'quantity': quantity,
                'location_id': location.id,
                'location_dest_id': location_dest.id,
                'company_id': company.id,
            })],
        })
        if scrap:
            move._action_scrap()
        else:
            move._action_done()
        return move


class DairyActivityMixin(models.AbstractModel):
    _name = 'dairy.activity.mixin'
    _description = "Dairy Reminder Helper"

    def _dairy_responsible_user(self):
        self.ensure_one()
        user = self.env['res.users']
        if 'user_id' in self._fields:
            user = self.user_id
        if not user and 'animal_id' in self._fields:
            user = self.animal_id.user_id or self.animal_id.shed_id.user_id
        if not user and 'shed_id' in self._fields:
            user = self.shed_id.user_id
        if not user:
            owners = self.env.ref('dairy_farm.group_dairy_owner').sudo().user_ids.filtered(
                lambda u: not u._is_superuser() and u.active and self.company_id in u.company_ids)
            user = owners[:1]
        return user or self.env.user

    def _dairy_schedule_activity(self, activity_xmlid, deadline, summary, note=''):
        """Schedule one reminder per record and activity type, skipping records that already have one open."""
        activity_type = self.env.ref(activity_xmlid)
        open_ids = set(self.env['mail.activity'].sudo().search([
            ('res_model', '=', self._name),
            ('res_id', 'in', self.ids),
            ('activity_type_id', '=', activity_type.id),
        ]).mapped('res_id'))
        created = self.browse()
        for record in self:
            if record.id in open_ids:
                continue
            record.activity_schedule(
                activity_xmlid, date_deadline=deadline, summary=summary, note=note,
                user_id=record._dairy_responsible_user().id)
            created |= record
        return created
