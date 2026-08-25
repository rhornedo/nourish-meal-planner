from nicegui import app, ui


def apply_theme() -> None:
    ui.colors(primary="#4F46E5", secondary="#0F766E", accent="#F59E0B", positive="#15803D")
    ui.add_head_html("""
        <meta name="theme-color" content="#f7f8fc">
        <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
        <style>
          :root { --ink: #172033; --muted: #667085; --line: #e7e9f2; --surface: #ffffff; }
          *, *::before, *::after { box-sizing: border-box; min-width: 0; }
          html { overflow-x: hidden; }
          body { background: #f7f8fc; color: var(--ink); font-family: Inter, ui-sans-serif, system-ui, sans-serif;
                 overflow-x: hidden; -webkit-text-size-adjust: 100%; }
          .page-shell { width: min(1180px, calc(100% - 32px)); margin: 0 auto; }
          .app-card { background: var(--surface); border: 1px solid var(--line); border-radius: 20px;
                      box-shadow: 0 8px 28px rgba(25, 32, 56, .055); }
          .subtle { color: var(--muted); }
          .eyebrow { color: #4f46e5; font-size: .73rem; font-weight: 800; letter-spacing: .09em; text-transform: uppercase; }
          .metric { background: linear-gradient(145deg, #fff, #fafaff); border: 1px solid var(--line); border-radius: 18px; }
          .day-card { min-width: 0; transition: transform .15s ease, box-shadow .15s ease; }
          .day-card:hover { transform: translateY(-2px); box-shadow: 0 12px 30px rgba(25,32,56,.08); }
          .week-grid { width: 100%; display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 12px; }
          .slot { border: 1px solid #eceefa; border-radius: 13px; background: #fbfbfe; }
          .slot-filled { border-color: #d9dcff; background: #f7f7ff; }
          .food-row { border-top: 1px solid #f0f1f5; }
          .q-btn { border-radius: 11px; font-weight: 650; letter-spacing: 0; }
          .q-field--outlined .q-field__control { border-radius: 12px; }
          .q-dialog__inner > div { border-radius: 22px; }
          .nourish-mobile-only { display: none !important; }
          .desktop-meal-grid { display: grid !important; }
          .summary-grid { display: grid !important; grid-template-columns: repeat(3, minmax(0, 1fr)) !important; }
          .responsive-grid-2 { display: grid !important; grid-template-columns: repeat(2, minmax(0, 1fr)) !important; }
          .responsive-grid-3 { display: grid !important; grid-template-columns: repeat(3, minmax(0, 1fr)) !important; }
          .responsive-actions { display: flex; flex-wrap: wrap; gap: 8px; }
          .responsive-actions > .q-btn { flex: 0 0 auto; }
          .break-anywhere { overflow-wrap: anywhere; word-break: break-word; }
          .guidance-preview { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3;
                              overflow: hidden; }
          .guidance-manager-preview { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 4;
                                      overflow: hidden; }
          .workout-card, .builder-workout-card { isolation: isolate; }
          .exercise-row, .builder-exercise-row, .library-row { transition: border-color .15s ease, background .15s ease; }
          .exercise-row:hover, .builder-exercise-row:hover, .library-row:hover { border-color: #c7d2fe; background: #fff; }
          .prescription-badges { display: flex; flex-wrap: wrap; align-items: center; }
          .prescription-badges .q-badge { white-space: normal; text-align: center; line-height: 1.15; }
          .compact-icon-actions { display: flex; flex-wrap: nowrap; flex-shrink: 0; }
          .builder-actions { max-width: 760px; }
          .prescription-fields { align-items: flex-end; }
          .snapshot-overlay { position: fixed; z-index: 6000; inset: 0; overflow: auto; padding: 24px;
                              background: #f7f8fc; }
          .snapshot-sheet { width: min(1050px, 100%); margin: 0 auto; padding: 20px; }
          .snapshot-meals { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
          .snapshot-meal { border: 1px solid var(--line); border-radius: 15px; padding: 14px; background: #fff; }
          .snapshot-food-grid { display: grid; grid-template-columns: minmax(76px, .75fr) minmax(0, 1.4fr) auto;
                                gap: 6px 8px; align-items: center; }
          @media (max-width: 900px) {
            body { padding-bottom: calc(72px + env(safe-area-inset-bottom)); }
            .page-shell { width: calc(100% - 24px); }
            .nourish-desktop-only, .desktop-nav, .desktop-meal-grid { display: none !important; }
            .nourish-mobile-only { display: flex !important; }
            .app-header-row { min-height: 56px !important; flex-wrap: nowrap !important; }
            .brand-logo { width: 36px !important; height: 36px !important; border-radius: 11px !important; }
            .brand-title { font-size: 1rem !important; }
            .mobile-profile { width: 40px !important; height: 40px !important; min-width: 40px !important; padding: 0 !important; }
            .hero-shell { padding-top: 14px !important; padding-bottom: 12px !important; gap: 2px !important; }
            .hero-eyebrow { font-size: .62rem !important; }
            .hero-title { font-size: 1.55rem !important; line-height: 1.12 !important; }
            .hero-subtitle { font-size: .86rem !important; line-height: 1.35 !important; }
            .app-content { gap: 12px !important; padding-bottom: 28px !important; }
            .app-card { border-radius: 16px; box-shadow: 0 5px 18px rgba(25, 32, 56, .045); }
            .mobile-card { padding: 14px !important; }
            .mobile-stack { align-items: stretch !important; flex-direction: column !important; flex-wrap: nowrap !important; }
            .mobile-stack > * { width: 100%; }
            .responsive-actions { width: 100% !important; }
            .responsive-actions > .q-btn { flex: 1 1 calc(50% - 4px); min-height: 42px; }
            .summary-grid { gap: 8px !important; }
            .responsive-grid-2, .responsive-grid-3 { grid-template-columns: minmax(0, 1fr) !important; gap: 12px !important; }
            .summary-grid .metric { min-height: 86px; padding: 10px 6px !important; gap: 3px !important;
                                    flex-direction: column !important; justify-content: center; text-align: center; }
            .summary-grid .metric-icon { width: 28px !important; height: 28px !important; border-radius: 9px !important; }
            .summary-grid .metric-icon .q-icon { font-size: 17px !important; }
            .summary-grid .metric-value { font-size: 1.25rem !important; line-height: 1.1 !important; }
            .summary-grid .metric-label { font-size: .68rem !important; line-height: 1.15 !important; }
            .day-controls { padding: 12px !important; }
            .day-controls-inner { width: 100% !important; justify-content: center !important; gap: 2px !important; }
            .day-date { min-width: 0 !important; flex: 1 1 auto; }
            .day-date .text-2xl { font-size: 1.22rem !important; }
            .day-actions { width: 100%; }
            .day-actions > .q-btn { flex: 1 1 auto; }
            .mobile-day-card { display: block !important; padding: 0 !important; overflow: hidden; }
            .mobile-meal-section { padding: 12px 14px; }
            .mobile-meal-section + .mobile-meal-section { border-top: 1px solid var(--line); }
            .mobile-meal-title { font-size: 1rem !important; }
            .mobile-formula { font-size: .69rem !important; line-height: 1.2 !important; }
            .mobile-food-grid { display: grid !important; grid-template-columns: minmax(68px, .7fr) minmax(0, 1.4fr) auto;
                                gap: 5px 8px !important; align-items: center; }
            .mobile-food-grid .q-badge { white-space: nowrap; }
            .mobile-meal-actions { margin-top: 8px; display: flex; gap: 6px; }
            .mobile-meal-actions > .q-btn { min-height: 34px; flex: 1 1 0; font-size: .75rem; }
            .snapshot-overlay { padding: 8px; }
            .snapshot-sheet { padding: 12px !important; border-radius: 14px !important; }
            .snapshot-meals { grid-template-columns: 1fr; gap: 0; }
            .snapshot-meal { border: 0; border-radius: 0; padding: 10px 2px; }
            .snapshot-meal + .snapshot-meal { border-top: 1px solid var(--line); }
            .snapshot-food-grid { grid-template-columns: minmax(68px, .7fr) minmax(0, 1.4fr) auto;
                                  gap: 4px 7px; }
            .snapshot-food-grid .q-badge { white-space: nowrap; }
            .week-header { align-items: stretch !important; flex-direction: column !important; }
            .week-actions { width: 100%; justify-content: flex-start !important; }
            .week-actions > .q-btn { flex: 1 1 auto; }
            .week-grid { grid-template-columns: 1fr; gap: 10px; }
            .day-card { padding: 12px !important; }
            .slot { padding: 9px 10px !important; }
            .document-actions, .export-actions { width: 100%; }
            .document-actions > .q-btn, .export-actions > .q-btn { flex: 1 1 calc(50% - 4px); }
            .formula-card .q-item { padding: 10px 8px !important; }
            .formula-card .q-item__section--avatar { min-width: 32px !important; padding-right: 8px !important; }
            .formula-card .q-item__label { white-space: normal; overflow-wrap: anywhere; }
            .formula-card .q-item__label--caption { font-size: .7rem !important; line-height: 1.2 !important; }
            .plan-option-row { align-items: center !important; }
            .plan-option-row > .q-badge { flex-shrink: 0; }
            .document-card-header { align-items: flex-start !important; }
            .wellness-heading { align-items: flex-start !important; }
            .wellness-details .q-item { min-height: 42px !important; padding: 8px 10px !important; }
            .wellness-details .q-item__label { font-size: .78rem !important; font-weight: 700; }
            .workout-hero, .builder-workout-header { padding: 14px !important; }
            .workout-header, .builder-workout-header-row, .exercise-row-main,
            .builder-exercise-main, .library-row-main, .template-row, .builder-heading,
            .dialog-heading { align-items: stretch !important; flex-direction: column !important; }
            .workout-header > .q-badge { align-self: flex-start; }
            .exercise-row, .builder-exercise-row { padding: 12px !important; }
            .prescription-badges { width: 100%; justify-content: flex-start !important; }
            .prescription-badges .q-badge { flex: 0 1 auto; }
            .compact-icon-actions { width: 100%; justify-content: flex-end; flex-wrap: wrap; border-top: 1px solid var(--line); padding-top: 6px; }
            .builder-workout-header .compact-icon-actions { border-top-color: rgba(255,255,255,.15); }
            .builder-actions { width: 100%; max-width: none; }
            .builder-actions > .q-btn { flex: 1 1 calc(50% - 4px); }
            .prescription-fields { align-items: stretch !important; flex-direction: column !important; }
            .prescription-fields > * { width: 100% !important; }
            .dialog-heading > .q-btn { width: 100%; min-height: 42px; }
            .library-row .compact-icon-actions { justify-content: flex-start; }
            .nutritionist-toolbar, .catalog-heading, .admin-assignment, .portion-heading,
            .portion-option-row, .option-field-row { align-items: stretch !important; flex-direction: column !important; }
            .nutritionist-toolbar > *, .catalog-heading > *, .admin-assignment > *,
            .portion-heading > *, .portion-option-row > *, .option-field-row > * { width: 100% !important; }
            .nutritionist-actions { width: 100%; display: grid !important; grid-template-columns: 1fr 1fr; }
            .nutritionist-actions > .q-btn { width: 100%; }
            .catalog-group-header { gap: 4px !important; }
            .catalog-group-header > .q-column { flex: 1 1 0; }
            .catalog-option-row { align-items: flex-start !important; gap: 8px !important; }
            .catalog-option-row > .q-column { flex: 1 1 0; }
            .q-dialog__inner { padding: 8px !important; }
            .q-dialog__inner > .q-card { width: calc(100vw - 16px) !important; max-width: calc(100vw - 16px) !important;
                                         max-height: calc(100dvh - 16px) !important; border-radius: 16px !important; }
            .q-dialog__inner .q-card__section { padding: 14px !important; }
            .q-dialog__inner .q-card__section .text-2xl { font-size: 1.35rem !important; line-height: 1.2 !important; }
            .q-dialog__inner .q-card__actions { padding: 10px 14px 14px !important; flex-wrap: wrap; gap: 6px; }
            .q-dialog__inner .q-card__actions > .q-btn,
            .q-dialog__inner .q-card__actions > .q-row > .q-btn { flex: 1 1 auto; min-height: 40px; }
            .q-dialog__inner .q-card__actions > .q-row { width: 100%; flex-wrap: wrap; }
            .q-dialog__inner .food-row { align-items: stretch !important; flex-direction: column !important; }
            .q-dialog__inner .food-row > .w-44,
            .q-dialog__inner .food-row > .w-36,
            .q-dialog__inner .food-row > .w-32 { width: 100% !important; }
            .q-dialog__inner .q-scrollarea { max-width: 100%; }
            .auth-card { padding: 20px !important; border-radius: 18px !important; }
            .auth-title { font-size: 1.75rem !important; }
            .mobile-bottom-nav { position: fixed; z-index: 5000; left: 0; right: 0; bottom: 0;
                                 height: calc(64px + env(safe-area-inset-bottom)); padding: 5px 6px env(safe-area-inset-bottom);
                                 background: rgba(255,255,255,.97); border-top: 1px solid var(--line);
                                 box-shadow: 0 -8px 24px rgba(25,32,56,.08); backdrop-filter: blur(16px); }
            .mobile-nav-item { height: 54px; min-width: 0 !important; border-radius: 12px !important;
                               font-size: .67rem !important; line-height: 1 !important; padding: 4px 2px !important; }
            .mobile-nav-item .q-icon { font-size: 21px !important; }
            .mobile-nav-item .q-btn__content { gap: 2px !important; }
            .long-email { overflow-wrap: anywhere; }
          }
          @media (max-width: 1100px) and (min-width: 901px) {
            .week-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
            .responsive-grid-3 { grid-template-columns: minmax(0, 1fr) !important; }
            .desktop-nav .q-btn { padding-inline: 9px !important; }
          }
        </style>
    """)


def shell(active: str, title: str, subtitle: str, user=None) -> None:
    ui.timer(0.05, lambda: ui.run_javascript("window.scrollTo({top: 0, behavior: 'instant'})"), once=True)
    with ui.header().classes("bg-white/95 text-slate-900 border-b border-slate-200 backdrop-blur"):
        with ui.row().classes("page-shell app-header-row min-h-16 items-center justify-between"):
            with ui.row().classes("items-center gap-3"):
                with ui.element("div").classes("brand-logo h-10 w-10 rounded-xl bg-indigo-600 text-white flex items-center justify-center"):
                    ui.icon("restaurant", size="23px")
                with ui.column().classes("gap-0"):
                    ui.label("Nourish Plan").classes("brand-title text-lg font-black leading-tight")
                    ui.label("Meal rules, made practical").classes("text-[11px] subtle nourish-desktop-only")
            role_items = {
                "patient": [
                    ("Today", "/today", "today", "today"),
                    ("My week", "/", "calendar_month", "week"),
                    ("My plan", "/plan", "rule", "plan"),
                    ("Wellness", "/wellness", "self_improvement", "wellness"),
                ],
                "nutritionist": [("Patients", "/nutritionist", "groups", "nutritionist")],
                "admin": [("Admin", "/admin", "admin_panel_settings", "admin"), ("Patients", "/nutritionist", "groups", "nutritionist")],
            }
            with ui.row().classes("desktop-nav items-center gap-1"):
                for label, path, icon, key in role_items.get(user.role if user else "patient", []):
                    props = "unelevated" if key == active else "flat"
                    color = "primary" if key == active else "grey-8"
                    ui.button(label, icon=icon, on_click=lambda p=path: ui.navigate.to(p)) \
                        .props(f"{props} no-caps color={color}").classes("px-3")
                if user:
                    ui.button(user.full_name, icon="account_circle", on_click=lambda: ui.navigate.to("/profile")) \
                        .props("flat no-caps color=grey-8")
            if user:
                ui.button(icon="account_circle", on_click=lambda: ui.navigate.to("/profile")) \
                    .props("flat round color=grey-8 aria-label=Profile").classes("nourish-mobile-only mobile-profile")
    if user:
        with ui.row().classes("nourish-mobile-only mobile-bottom-nav items-center justify-around"):
            mobile_items = list(role_items.get(user.role, []))
            mobile_items.append(("Profile", "/profile", "account_circle", "profile"))
            for label, path, icon, key in mobile_items:
                props = "unelevated" if key == active else "flat"
                color = "primary" if key == active else "grey-7"
                ui.button(label, icon=icon, on_click=lambda p=path: ui.navigate.to(p)) \
                    .props(f"{props} stack dense no-caps color={color}").classes("mobile-nav-item grow")
    with ui.column().classes("page-shell hero-shell gap-1 pt-8 pb-5"):
        workspace = {
            "patient": "PATIENT WORKSPACE", "today": "PATIENT WORKSPACE",
            "week": "PATIENT WORKSPACE", "plan": "PATIENT WORKSPACE",
            "wellness": "PATIENT WORKSPACE",
            "nutritionist": "NUTRITIONIST WORKSPACE", "admin": "ADMIN WORKSPACE",
            "profile": f"{user.role.upper()} WORKSPACE" if user else "NOURISH PLAN",
        }.get(active, "NOURISH PLAN")
        ui.label(workspace).classes("eyebrow hero-eyebrow")
        ui.label(title).classes("hero-title text-3xl sm:text-4xl font-black tracking-tight break-anywhere")
        ui.label(subtitle).classes("hero-subtitle text-base subtle max-w-3xl")


def empty_state(icon: str, title: str, detail: str) -> None:
    with ui.column().classes("w-full items-center text-center py-8 gap-2"):
        ui.icon(icon, size="38px").classes("text-slate-300")
        ui.label(title).classes("font-bold")
        ui.label(detail).classes("text-sm subtle max-w-md")


def confirm_dialog(title: str, detail: str, action) -> None:
    with ui.dialog() as dialog, ui.card().classes("p-2 w-[min(420px,94vw)]"):
        with ui.card_section():
            ui.label(title).classes("text-xl font-bold")
            ui.label(detail).classes("subtle mt-1")
        with ui.card_actions().classes("justify-end"):
            ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
            ui.button("Delete", icon="delete", on_click=lambda: (action(), dialog.close())).props("unelevated no-caps color=negative")
    dialog.open()
