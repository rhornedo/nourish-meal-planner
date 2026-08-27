"""Conservative, source-traceable calorie references for the master food list.

USDA values are reported per 100 g edible portion. Practical units below use a
USDA gram weight for the named portion when available. ``similar`` references
are intentionally labelled because cheese, yogurt, cereal, and fortified milk
can vary meaningfully by recipe or brand. Unknown foods stay unverified rather
than receiving a guessed value.
"""

from dataclasses import dataclass
import re
import unicodedata


USDA_SOURCE = "USDA FoodData Central"
USDA_DOCS_URL = "https://fdc.nal.usda.gov/Foundation_Foods_Documentation/"


@dataclass(frozen=True)
class CalorieReference:
    ingredient: str
    unit: str
    calories_per_unit: float | None
    reference_food: str
    fdc_id: int | None = None
    quality: str = "usda_direct"  # usda_direct, usda_similar, label, custom, unverified
    note: str = ""

    @property
    def source_name(self) -> str:
        return USDA_SOURCE if self.fdc_id else ""

    @property
    def source_url(self) -> str:
        if not self.fdc_id:
            return ""
        return f"https://fdc.nal.usda.gov/fdc-app.html#/food-details/{self.fdc_id}/nutrients"


def _normalized(value: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", ascii_value).strip()


def _ref(
    ingredient: str,
    unit: str,
    kcal_per_100g: float,
    grams_per_unit: float,
    reference_food: str,
    fdc_id: int,
    *,
    quality: str = "usda_direct",
    note: str = "",
) -> CalorieReference:
    return CalorieReference(
        ingredient=ingredient,
        unit=unit,
        calories_per_unit=round(kcal_per_100g * grams_per_unit / 100, 6),
        reference_food=reference_food,
        fdc_id=fdc_id,
        quality=quality,
        note=note,
    )


_REFERENCES = [
    # Protein foods
    _ref("egg", "piece", 155, 50, "Egg, whole, cooked, hard-boiled; 1 large (50 g)", 173424),
    _ref("egg white", "g", 52, 1, "Egg white, raw, fresh", 172183),
    _ref("cooked chicken breast", "g", 165, 1, "Chicken breast, meat only, cooked, roasted", 171477),
    _ref("cooked turkey breast", "g", 147, 1, "Turkey breast, meat only, cooked, roasted", 171496),
    _ref("cooked lean beef", "g", 165, 1, "Beef top sirloin, separable lean, cooked", 173050),
    _ref("cooked ground lean beef", "g", 230, 1, "Ground beef, 90% lean, cooked", 171794),
    _ref("cooked pork loin", "g", 178, 1, "Pork loin, separable lean, cooked", 168311),
    _ref("cooked white fish", "g", 85, 1, "Pacific cod, cooked", 171990, quality="usda_similar", note="Representative lean white fish; species and preparation change calories."),
    _ref("cooked salmon", "g", 206, 1, "Atlantic salmon, farmed, cooked", 175168),
    _ref("drained tuna", "g", 116, 1, "Light tuna, canned in water, drained", 171986),
    _ref("tuna", "can", 116, 165, "Light tuna, canned in water, drained; 1 can (165 g)", 171986, quality="usda_similar", note="Verify the drained weight and nutrition label on the selected can."),
    _ref("cooked shrimp", "g", 99, 1, "Shrimp, cooked", 175180),
    _ref("tofu", "g", 144, 1, "Tofu, firm, prepared with calcium", 172475),
    _ref("tempeh", "g", 195, 1, "Tempeh, cooked", 172467),
    _ref("cooked lentils", "cup", 116, 198, "Lentils, mature seeds, cooked; 1 cup (198 g)", 172421),
    # Carbohydrates
    _ref("corn tortilla", "piece", 218, 24, "Corn tortilla; 1 tortilla (24 g)", 175036),
    _ref("flour tortilla", "piece", 306, 30, "Flour tortilla; 1 medium tortilla (30 g)", 175037),
    _ref("tostada", "piece", 474, 12.3, "Tostada shell; 1 piece (12.3 g)", 167525),
    _ref("sandwich bread", "slice", 266, 29, "White bread; 1 slice (29 g)", 174924, quality="usda_similar", note="Bread calories vary by brand and slice weight."),
    _ref("whole grain bread", "slice", 252, 32, "Whole-wheat bread; 1 slice (32 g)", 172688, quality="usda_similar", note="Bread calories vary by brand and slice weight."),
    _ref("medium bolillo", "piece", 318, 98, "Mexican bolillo; 1 roll (98 g)", 174078),
    _ref("cooked rice", "cup", 130, 158, "White rice, cooked; 1 cup (158 g)", 168878),
    _ref("cooked pasta", "cup", 158, 124, "Enriched pasta, cooked; 1 cup spaghetti not packed (124 g)", 169737, quality="usda_similar", note="Cup weight varies with pasta shape; weighing cooked grams is more precise."),
    _ref("potato", "g", 86, 1, "Potato, cooked", 170440),
    _ref("potato", "cup", 86, 156, "Potato, cooked; 1 cup (156 g)", 170440),
    _ref("sweet potato", "g", 90, 1, "Sweet potato, baked", 168483),
    _ref("raw oats", "g", 379, 1, "Oats, dry", 173904),
    _ref("cooked beans", "cup", 132, 172, "Black beans, cooked; 1 cup (172 g)", 173735, quality="usda_similar", note="Representative cooked black beans; bean variety changes calories."),
    _ref("cooked quinoa", "cup", 120, 185, "Quinoa, cooked; 1 cup (185 g)", 168917),
    _ref("prepared pancakes", "g", 227, 1, "Pancakes, plain, prepared", 175009),
    _ref("breakfast cereal", "g", 384, 1, "Corn flakes cereal", 174648, quality="usda_similar", note="Cereal varies by product; replace with the package label when known."),
    # Vegetables
    _ref("mushrooms", "cup", 22, 70, "White mushrooms, raw; 1 cup sliced (70 g)", 169251),
    _ref("zucchini", "cup", 17, 124, "Zucchini, raw; 1 cup chopped (124 g)", 169291),
    _ref("carrots", "cup", 41, 128, "Carrots, raw; 1 cup chopped (128 g)", 170393),
    _ref("broccoli", "cup", 34, 91, "Broccoli, raw; 1 cup chopped (91 g)", 170379),
    _ref("cauliflower", "cup", 25, 107, "Cauliflower, raw; 1 cup chopped (107 g)", 169986),
    _ref("red bell pepper", "cup", 26, 149, "Red sweet pepper, raw; 1 cup chopped (149 g)", 170108),
    _ref("green bell pepper", "cup", 20, 149, "Green sweet pepper, raw; 1 cup chopped (149 g)", 170427),
    _ref("onion", "cup", 40, 160, "Onion, raw; 1 cup chopped (160 g)", 170000),
    _ref("spinach", "cup", 23, 30, "Spinach, raw; 1 cup (30 g)", 168462),
    _ref("lettuce", "cup", 15, 36, "Green leaf lettuce; 1 cup shredded (36 g)", 169249),
    _ref("cucumber", "cup", 15, 104, "Cucumber with peel; 1 cup sliced (104 g)", 168409),
    _ref("tomato", "cup", 18, 180, "Tomatoes, raw; 1 cup chopped (180 g)", 170457),
    _ref("green beans", "cup", 31, 100, "Green beans, raw; 1 cup (100 g)", 169961),
    _ref("asparagus", "cup", 20, 134, "Asparagus, raw; 1 cup (134 g)", 168389),
    _ref("mixed vegetables", "cup", 65, 182, "Mixed vegetables, frozen, cooked; 1 cup (182 g)", 170472, quality="usda_similar", note="The vegetable blend can change the estimate."),
    # Fruit
    _ref("banana", "piece", 89, 118, "Banana, raw; 1 medium (118 g)", 173944),
    _ref("apple", "piece", 52, 182, "Apple with skin; 1 medium (182 g)", 171688),
    _ref("mango", "piece", 60, 336, "Mango, raw; edible portion of 1 fruit (336 g)", 169910),
    _ref("orange", "piece", 47, 131, "Orange; 1 fruit (131 g)", 169097),
    _ref("pear", "piece", 57, 178, "Pear; 1 medium (178 g)", 169118),
    _ref("strawberries", "cup", 32, 152, "Strawberries; 1 cup halves (152 g)", 167762),
    _ref("berries", "cup", 57, 148, "Blueberries; 1 cup (148 g)", 171711, quality="usda_similar", note="Representative blueberries; specify the berry for a more accurate value."),
    _ref("grapes", "cup", 69, 151, "Grapes; 1 cup (151 g)", 174683),
    _ref("pineapple", "cup", 50, 165, "Pineapple; 1 cup chunks (165 g)", 169124),
    _ref("papaya", "cup", 43, 145, "Papaya; 1 cup pieces (145 g)", 169926),
    # Dairy and similar foods
    _ref("high protein 1 milk", "cup", 48, 246, "Protein-fortified 1% milk; 1 cup (246 g)", 171268, quality="usda_similar", note="Fortified milk varies by brand; use the package label when available."),
    _ref("skyr", "g", 59, 1, "Nonfat plain Greek yogurt", 170894, quality="usda_similar", note="Skyr varies by brand; use the package label when available."),
    _ref("greek yogurt", "g", 59, 1, "Nonfat plain Greek yogurt", 170894, quality="usda_similar", note="Use the package label for the selected fat level and brand."),
    _ref("panela cheese", "g", 299, 1, "Queso fresco", 172223, quality="usda_similar", note="Panela varies by producer; replace with the package label when available."),
    _ref("oaxaca cheese", "g", 356, 1, "Mexican asadero cheese", 173437, quality="usda_similar", note="Oaxaca cheese varies by producer; replace with the package label when available."),
    _ref("cottage cheese", "g", 81, 1, "Cottage cheese, 2% milkfat", 172182, quality="usda_similar", note="Select a reference matching the prescribed fat level."),
    _ref("low fat milk", "ml", 42, 1, "Low-fat milk, 1%", 170872),
    # Fats and extras
    _ref("avocado", "g", 160, 1, "Avocado, raw", 171705),
    _ref("peanut butter", "g", 598, 1, "Peanut butter, smooth", 172470),
    _ref("almond butter", "g", 614, 1, "Almond butter", 168588),
    _ref("almonds", "g", 579, 1, "Almonds", 170567),
    _ref("walnuts", "g", 654, 1, "Walnuts", 170187),
    _ref("olive oil", "tsp", 884, 4.5, "Olive oil; 1 teaspoon (4.5 g)", 171413),
    _ref("chia seeds", "g", 486, 1, "Chia seeds", 170554),
    # Drinks
    _ref("black coffee", "serving", 1, 237, "Brewed coffee; 1 cup (237 g)", 171890),
    _ref("tea", "serving", 1, 237, "Brewed tea; 1 cup (237 g)", 173227),
    _ref("plain water", "ml", 0, 1, "Water", 174158),
]


REFERENCE_BY_KEY = {
    (_normalized(reference.ingredient), _normalized(reference.unit)): reference
    for reference in _REFERENCES
}

INGREDIENT_ALIASES = {
    "charras jalapeno tostada": "tostada",
    "cooked steamed rice": "cooked rice",
    "cooked pasta without oil": "cooked pasta",
    "kellogg s cereal": "breakfast cereal",
}


def calorie_reference_for(ingredient: str, unit: str) -> CalorieReference | None:
    normalized_ingredient = _normalized(ingredient)
    normalized_ingredient = INGREDIENT_ALIASES.get(normalized_ingredient, normalized_ingredient)
    return REFERENCE_BY_KEY.get((normalized_ingredient, _normalized(unit)))


def reference_status(reference: CalorieReference | None) -> str:
    if not reference or reference.calories_per_unit is None:
        return "Needs a verified calorie value"
    if reference.quality == "usda_direct":
        return "USDA reference"
    if reference.quality == "usda_similar":
        return "USDA similar-food estimate"
    if reference.quality == "label":
        return "Package-label value"
    return "Nutritionist-entered value"
