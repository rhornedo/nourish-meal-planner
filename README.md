# MealPlan

A free, open-source meal planner for patients, nutritionists, and practice administrators. Nutritionists define each patient's meals as strict rule groups with exact portions; patients can generate or manually assemble only valid combinations, plan a week, and get an exact grocery list.

## Included in this first version

- Authentication with patient, nutritionist, and administrator roles
- Patient self-registration; nutritionist accounts created only by admins
- Admin-managed patient-to-nutritionist assignments
- Independent plan and exact quantities for every patient
- Patient, nutritionist, admin, and profile pages
- Patient-first **Today** view with large meal cards, food groups, and exact quantities
- Separate **My week**, **My plan**, and **Wellness** views for planning, formulas, and structured training
- Rule-based breakfast, lunch, and dinner formulas
- Exact quantities and units on every option
- Strict centralized validation (the UI cannot bypass the diet)
- Flexible equivalents: combine halves, thirds, quarters, or fifths within a required group
- Full-portion random suggestions that avoid immediately repeating the same combination
- Per-group replacement (change only protein, carbohydrate, fruit, or an optional extra)
- Blank “Build my own” worksheet with live equivalent totals and approved options
- Reusable nutritionist plan templates with independent copies for new patients
- Searchable master food library with 73 proteins, carbohydrates, vegetables, fruits, dairy choices, healthy fats, and beverages
- Copy or move an entire patient rule block between breakfast, lunch, and dinner; matching destination groups merge without overwriting their portions
- Reorder meal-rule blocks with up/down controls
- Bulk patient portion worksheet with group scaling and fraction previews
- One-click assignment to a day and meal slot
- Weekly grocery aggregation, preserving units
- A patient document library with focused PDFs for planned meals, diet formulas/options, exercise/advice, and groceries, plus a complete plan
- Download plus the device share sheet (including AirDrop on compatible Apple devices)
- Patient workout cards grouped by muscle group, with exact sets, repetitions, rest, equipment, and technique notes
- Shared master exercise library with editable prescription defaults and patient-specific overrides
- Reusable workout templates that create independent patient copies
- Copy/move individual exercises, duplicate/reorder complete workouts, reorder exercises, and save a muscle-group section as an exercise-block template
- Clinic-wide standard reminders that stay visible without repetitive daily checkboxes
- Patient-specific reminders that can be copied to another profile or saved as reusable templates
- Portion-, meal-, and day-level calorie estimates with source quality shown in the patient picker, Today view, screenshot sheet, weekly planner, and PDFs
- USDA FoodData Central master references, with explicit similar-food labels and package-label overrides for variable branded foods
- Plain-language exercise explanations plus separate technique and patient notes on every prescription
- SQLite locally; `DATABASE_URL` support for Neon Postgres
- Seed breakfast rules: panela cheese is **90 g** and avocado is an optional **30 g** extra compatible with every breakfast protein

## Run locally in VS Code

Requires Python 3.11 or newer.

1. Open this folder in VS Code.
2. Open a terminal and create an environment:

   ```bash
   python -m venv .venv
   ```

3. Activate it:

   macOS/Linux:

   ```bash
   source .venv/bin/activate
   ```

   Windows PowerShell:

   ```powershell
   .venv\Scripts\Activate.ps1
   ```

4. Install and run:

   ```bash
   pip install -r requirements-dev.txt
   cp .env.example .env  # on Windows, copy the file in Explorer
   python main.py
   ```

5. Open the URL shown in the terminal (normally `http://localhost:8080`). NiceGUI is responsive, so the same page works from a phone on your local network.

If port 8080 is occupied, set `PORT=8081` in `.env` and open `http://localhost:8081`.
Local development binds to `127.0.0.1` for reliable startup on macOS; the
included Render configuration overrides this to `0.0.0.0` when deployed.

Automatic NiceGUI reload is disabled by default to avoid duplicate port binding
on macOS. You can opt in later with `NICEGUI_RELOAD=true` in `.env`.

### Local clinic accounts

Development mode creates these accounts automatically:

| Role | Email | Password |
|---|---|---|
| Patient - Ricardo Hornedo | `richiehornedo@gmail.com` | Existing password is preserved; new databases use `ricardo1234` |
| Patient - Sophia Kim | `sophiakim@nourish.local` | `sophia1234` |
| Patient - Brenda Malacara | `brendamalacara@nourish.local` | `brenda1234` |
| Nutritionist - Ian Caldera | `ian@nourish.local` | `ian12345` |
| Admin | `admin@nourish.local` | `admin1234` |

The previous Demo Patient data is transferred to Ricardo and that demo login is disabled. Ricardo and Sophia are assigned to Ian; Brenda has an account and assignment but intentionally starts without a meal plan. Temporary passwords can be changed from **Profile**.

Production creates the first admin from `ADMIN_EMAIL`, `ADMIN_NAME`, and `ADMIN_PASSWORD`. The named clinic accounts are created in production only when the corresponding `IAN_PASSWORD`, `RICARDO_PASSWORD`, `SOPHIA_PASSWORD`, and `BRENDA_PASSWORD` secrets are supplied. Existing account passwords are preserved during startup migrations.

## Tests

```bash
python -m pytest -q
```

## Project layout

```text
main.py                         app startup
meal_planner/
  config.py                     environment configuration
  database.py                   database engine/session
  models.py                     SQLModel tables
  seed.py                       editable starter diet
  services/
    auth.py                     password hashing, accounts, assignments
    exports.py                  short-lived secure PDF download links
    guidance.py                legacy guidance compatibility
    pdf_export.py               printable weekly patient plan
    rules.py                    validation and generation
    planner.py                  weekly planning and groceries
    templates.py                reusable nutritionist plan templates
    nutrition.py                calorie backfill, snapshots, and safe totals
    wellness.py                 exercise library, workouts, templates, and reminders
  nutrition_catalog.py          source-traceable master calorie references
  master_catalog.py             searchable food identities (no global portions)
  ui/
    pages.py                    patient, nutritionist, wellness, and export pages
    theme.py                    visual shell and responsive style
tests/                           rule and grocery tests
```

## Customize the starter diet

The easiest starting point is `meal_planner/seed.py`. Existing databases are preserved by the additive startup migration. In the app, nutritionists can switch patients and create/edit/delete groups and options without editing code.

Quantities are grocery quantities, not free-form text. Ingredients aggregate only when both the normalized ingredient name and unit match. For example, two 90 g panela meals become 180 g; grams are never silently combined with pieces.

Required meal groups always total exactly one prescribed equivalent. A patient can choose one full option or combine up to five foods using halves, thirds, quarters, and fifths. Examples include 0.5 cup rice plus 0.5 cup beans; four vegetables at 0.25 cup each; or five different proteins at one fifth of each patient's prescribed full-equivalent amount. Optional extras keep their complete prescribed quantity. The grocery list stores and sums every scaled ingredient quantity.

Every food option belongs to one patient's plan. If Patient A's breakfast chicken equivalent is 90 g and Patient B's is 120 g, selecting half chicken calculates 45 g for Patient A and 60 g for Patient B. Nutritionists choose a patient first, then add or edit that patient's groups, foods, quantities, and units independently.

Generated suggestions intentionally use one full option per required group. Mixed recipes are an explicit patient choice in **Build my own**, which opens blank and shows a live selected-versus-required equivalent total for every group.

The patient landing page is **Today**. It shows each planned meal as a detailed card with its formula, required groups, selected foods, exact quantities, estimated meal calories, and the estimated day total. **Screenshot view** includes the same calorie detail and the prescribed daily target. **My week** keeps the compact seven-day planning view. **My plan** presents calorie/protein targets, the formula and full approved amount for every option, plus the patient document library. **Wellness** presents each workout as a visual prescription: exercises are grouped by muscle area and show sets, repetitions, rest, equipment, a plain-language explanation, and separate technique or patient notes. Patient-specific reminders appear before the clinic defaults without asking the patient to check the same boxes every day.

Patients can export the selected week from **Today** or **My week**. **My plan** adds separate files for planned meals, diet formulas/options, exercise/advice, groceries, and the complete plan. **Download PDF** saves a print-ready document; **Share / AirDrop** opens the native share sheet where the browser and device support file sharing. On a Mac/browser combination that does not expose the share sheet, the app downloads the PDF so it can be shared from Finder with **Share → AirDrop**.

For an efficient nutritionist workflow, customize one patient plan and save it as a reusable template. A new patient receives a deep, independent copy of all meal groups, foods, ingredients, units, and baseline quantities. Open **Portion worksheet** to adjust the copied patient's complete plan in one screen, optionally scale a group by percentage, and see automatic ½, ⅓, ¼, and ⅕ quantity references before saving everything together.

Open **Wellness builder** from a patient's plan to create and reorder workouts, prescribe from the master exercise library, adjust exact patient sets/repetitions/rest, and copy or move an exercise between routines. A complete workout can be duplicated or saved as a reusable template. Each muscle-group section also has **Save block**, which creates a smaller exercise-block template that can be inserted into any workout on another patient's profile. Templates and master exercises provide fast defaults, while every assigned patient prescription is stored as an independent snapshot so later library edits cannot silently change an existing plan. The **Reminder center** manages patient-specific reminders, copies them to another profile, saves them as reusable templates, applies templates, and maintains clinic-wide defaults.

### Calorie reference safety

The master calorie catalog uses USDA FoodData Central values per 100 g and USDA gram weights for practical portions. Every saved food option records its reference, source link, and quality. Foods that only have a representative match (for example panela versus queso fresco, a cereal brand, or an unspecified white fish) are labelled as similar-food estimates. Nutritionists can replace those values with a package-label or recipe value and source note.

Calories are estimates, not a substitute for a clinician's prescribed target. If even one selected food has no verified value, the app does not present the total as complete: it displays a lower-bound total plus the number of items still requiring verification. Existing planned meals retain a calorie snapshot so later master-catalog changes do not silently rewrite prior plans.

Inside a patient's rule editor, **Add from master list** searches common foods by group but never supplies a universal serving. The nutritionist enters the exact full-equivalent amount for that patient. **Copy / move block** transfers a complete group such as Breakfast Protein into Lunch. If Lunch already has Protein, only missing foods are added and Lunch's existing patient-specific quantities stay unchanged.

## Put it online for free with Neon + Render

SQLite is only for local development. A free Render web service has an ephemeral filesystem, so a public deployment must use Postgres for persistence.

1. Create a free Neon project and copy its **direct** connection string.
2. Create a production-only database copy. This leaves the local database unchanged, deactivates the well-known demo accounts, and rotates any unchanged starter passwords for Ian, Sophia, and Brenda:

   ```bash
   python -m scripts.prepare_production_copy \
     --source meal_planner.db \
     --output /tmp/nourish-production.db \
     --credentials outputs/nourish-production-access.txt \
     --deactivate-email patient@hola.com
   ```

   The credentials file is private to the current computer user and ignored by Git. Share each temporary password privately, then have the user change it from **Profile** after signing in.
3. Transfer the secured copy's accounts, password hashes, plans, guidance, and planned meals into the empty Neon database:

   ```bash
   python -m scripts.migrate_sqlite_to_postgres --source /tmp/nourish-production.db
   ```

   Paste the Neon string at the private prompt. The migration refuses to write to a non-empty target, copies everything in one transaction, and never prints the credential.
4. Push this folder to GitHub.
5. In Render, create a Blueprint from the repository. The included `render.yaml` configures the free Python service.
6. When Render asks for `DATABASE_URL`, paste the same Neon connection string. Standard `postgresql://...` and explicit `postgresql+psycopg://...` URLs both work.
7. Deploy. Render provides the public `onrender.com` URL; the generated `STORAGE_SECRET` protects app sessions and download links.

The current clinic logins are preserved because their password hashes are migrated; no passwords belong in GitHub. For a completely fresh database instead, add `ADMIN_EMAIL`, `ADMIN_NAME`, and a strong `ADMIN_PASSWORD` as private Render environment variables before the first start.

The free Render service sleeps after 15 minutes without traffic, so its first request after being idle can take roughly a minute. Its local disk is temporary; Neon is the durable source of truth. Neon Free currently has no time limit but has usage/storage allowances, so monitor the project dashboard as the clinic grows.

For local Neon testing, change `.env`:

```dotenv
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require
```

No application code changes are required. The included `psycopg` driver supports that URL. Before storing real patient or health data, add authentication and complete the privacy/security work appropriate to your jurisdiction; this prototype intentionally does not claim regulatory compliance.

## Free/open-source stack

- Python
- NiceGUI
- SQLModel / SQLAlchemy
- SQLite locally
- PostgreSQL-compatible persistence for Neon
- Pytest

No paid API or AI service is used for meal generation.
