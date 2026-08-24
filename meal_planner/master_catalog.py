"""Open-source master food suggestions for the nutritionist editor.

These entries deliberately contain no patient quantity. Selecting an entry only
prefills its name, grocery ingredient, and practical unit; the nutritionist must
set the patient's full-equivalent amount.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class MasterFood:
    key: str
    category: str
    name: str
    ingredient: str
    unit: str


def _food(category: str, name: str, ingredient: str, unit: str) -> MasterFood:
    key = f"{category.lower()}:{ingredient.lower()}".replace(" ", "-")
    return MasterFood(key, category, name, ingredient, unit)


MASTER_FOODS = [
    # Proteins
    _food("Protein", "Eggs", "egg", "piece"),
    _food("Protein", "Egg whites", "egg white", "g"),
    _food("Protein", "Chicken breast", "cooked chicken breast", "g"),
    _food("Protein", "Turkey breast", "cooked turkey breast", "g"),
    _food("Protein", "Lean beef", "cooked lean beef", "g"),
    _food("Protein", "Ground lean beef", "cooked ground lean beef", "g"),
    _food("Protein", "Pork loin", "cooked pork loin", "g"),
    _food("Protein", "White fish", "cooked white fish", "g"),
    _food("Protein", "Salmon", "cooked salmon", "g"),
    _food("Protein", "Tuna", "drained tuna", "g"),
    _food("Protein", "Shrimp", "cooked shrimp", "g"),
    _food("Protein", "Tofu", "tofu", "g"),
    _food("Protein", "Tempeh", "tempeh", "g"),
    _food("Protein", "Lentils", "cooked lentils", "cup"),
    # Carbohydrates
    _food("Carbohydrate", "Corn tortillas", "corn tortilla", "piece"),
    _food("Carbohydrate", "Flour tortillas", "flour tortilla", "piece"),
    _food("Carbohydrate", "Tostadas", "tostada", "piece"),
    _food("Carbohydrate", "Sandwich bread", "sandwich bread", "slice"),
    _food("Carbohydrate", "Whole-grain bread", "whole-grain bread", "slice"),
    _food("Carbohydrate", "Medium bolillo", "medium bolillo", "piece"),
    _food("Carbohydrate", "Rice", "cooked rice", "cup"),
    _food("Carbohydrate", "Pasta", "cooked pasta", "cup"),
    _food("Carbohydrate", "Potato", "potato", "g"),
    _food("Carbohydrate", "Sweet potato", "sweet potato", "g"),
    _food("Carbohydrate", "Oats", "raw oats", "g"),
    _food("Carbohydrate", "Beans", "cooked beans", "cup"),
    _food("Carbohydrate", "Quinoa", "cooked quinoa", "cup"),
    _food("Carbohydrate", "Pancakes", "prepared pancakes", "g"),
    _food("Carbohydrate", "Breakfast cereal", "breakfast cereal", "g"),
    # Vegetables
    _food("Vegetables", "Mushrooms", "mushrooms", "cup"),
    _food("Vegetables", "Zucchini", "zucchini", "cup"),
    _food("Vegetables", "Carrots", "carrots", "cup"),
    _food("Vegetables", "Broccoli", "broccoli", "cup"),
    _food("Vegetables", "Cauliflower", "cauliflower", "cup"),
    _food("Vegetables", "Red bell pepper (pimiento rojo)", "red bell pepper", "cup"),
    _food("Vegetables", "Green bell pepper", "green bell pepper", "cup"),
    _food("Vegetables", "Onion", "onion", "cup"),
    _food("Vegetables", "Spinach", "spinach", "cup"),
    _food("Vegetables", "Lettuce", "lettuce", "cup"),
    _food("Vegetables", "Cucumber", "cucumber", "cup"),
    _food("Vegetables", "Tomato", "tomato", "cup"),
    _food("Vegetables", "Green beans", "green beans", "cup"),
    _food("Vegetables", "Asparagus", "asparagus", "cup"),
    _food("Vegetables", "Mixed vegetables", "mixed vegetables", "cup"),
    # Fruits
    _food("Fruit", "Banana", "banana", "piece"),
    _food("Fruit", "Apple", "apple", "piece"),
    _food("Fruit", "Mango", "mango", "piece"),
    _food("Fruit", "Orange", "orange", "piece"),
    _food("Fruit", "Pear", "pear", "piece"),
    _food("Fruit", "Strawberries", "strawberries", "cup"),
    _food("Fruit", "Berries", "berries", "cup"),
    _food("Fruit", "Grapes", "grapes", "cup"),
    _food("Fruit", "Pineapple", "pineapple", "cup"),
    _food("Fruit", "Papaya", "papaya", "cup"),
    _food("Fruit", "Chopped fruit", "chopped fruit", "cup"),
    # Dairy and dairy-like foods
    _food("Dairy", "High-protein 1% milk", "high-protein 1% milk", "cup"),
    _food("Dairy", "Skyr", "Skyr", "g"),
    _food("Dairy", "Greek yogurt", "Greek yogurt", "g"),
    _food("Dairy", "Panela cheese", "panela cheese", "g"),
    _food("Dairy", "Oaxaca cheese", "Oaxaca cheese", "g"),
    _food("Dairy", "Cottage cheese", "cottage cheese", "g"),
    _food("Dairy", "Low-fat milk", "low-fat milk", "ml"),
    # Healthy fats and optional extras
    _food("Healthy fat", "Avocado", "avocado", "g"),
    _food("Healthy fat", "Peanut butter", "peanut butter", "g"),
    _food("Healthy fat", "Almond butter", "almond butter", "g"),
    _food("Healthy fat", "Almonds", "almonds", "g"),
    _food("Healthy fat", "Walnuts", "walnuts", "g"),
    _food("Healthy fat", "Olive oil", "olive oil", "tsp"),
    _food("Healthy fat", "Chia seeds", "chia seeds", "g"),
    # Beverages
    _food("Beverage", "Black coffee", "black coffee", "serving"),
    _food("Beverage", "Tea", "tea", "serving"),
    _food("Beverage", "Plain water", "plain water", "ml"),
    _food("Beverage", "Electrolyte water", "electrolyte water", "ml"),
]

MASTER_BY_KEY = {food.key: food for food in MASTER_FOODS}
MASTER_CATEGORIES = tuple(dict.fromkeys(food.category for food in MASTER_FOODS))


def suggested_categories(group_name: str) -> tuple[str, ...]:
    """Infer useful master-list sections from a patient group label."""
    normalized = group_name.strip().lower()
    categories = []
    mappings = (
        (("protein", "meat", "fish"), "Protein"),
        (("carb", "starch", "grain"), "Carbohydrate"),
        (("vegetable", "veggie"), "Vegetables"),
        (("fruit",), "Fruit"),
        (("dairy", "milk", "cheese", "yogurt"), "Dairy"),
        (("fat", "extra", "avocado"), "Healthy fat"),
        (("beverage", "drink", "coffee", "tea"), "Beverage"),
    )
    for terms, category in mappings:
        if any(term in normalized for term in terms):
            categories.append(category)
    return tuple(categories) or MASTER_CATEGORIES


def foods_for_categories(categories: list[str] | tuple[str, ...]) -> list[MasterFood]:
    chosen = set(categories)
    return [food for food in MASTER_FOODS if food.category in chosen]
