from odoo import fields, models


class DairyBreed(models.Model):
    _name = 'dairy.breed'
    _description = "Breed"
    _order = 'name'

    name = fields.Char(required=True, translate=True)
    species = fields.Selection(
        [('cow', "Cow"), ('buffalo', "Buffalo")], required=True, default='cow')
    active = fields.Boolean(default=True)
    note = fields.Text()

    _name_uniq = models.Constraint('unique(name, species)', "This breed already exists.")
