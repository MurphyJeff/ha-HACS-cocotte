"""Constants for Cocotte."""

DOMAIN = "cocotte"
EVENT = "cocotte_event"
STORAGE_VERSION = 1
SIGNAL_UPDATE = "cocotte_update_{}"

CONF_HENS = "poules"
CONF_LAYERS = "pondeuses"
CONF_BAG_KG = "sac_kg"
CONF_BAG_PRICE = "prix_sac"
CONF_G_PER_HEN = "grammes_par_poule"
CONF_DEWORM_DAYS = "vermifuge_jours"
CONF_LOW_DAYS = "grain_alerte_jours"
CONF_SEASON_MONTH = "debut_saison"
CONF_START = "depart"

DEFAULTS = {
    CONF_HENS: 6,
    CONF_LAYERS: 6,
    CONF_BAG_KG: 20.0,
    CONF_BAG_PRICE: 0.0,
    CONF_G_PER_HEN: 90.0,
    CONF_DEWORM_DAYS: 180,
    CONF_LOW_DAYS: 5,
    CONF_SEASON_MONTH: 9,
}

JOURNAL_ATTR_SIZE = 20
