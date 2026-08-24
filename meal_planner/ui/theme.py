from nicegui import app, ui


def apply_theme() -> None:
    ui.colors(primary="#4F46E5", secondary="#0F766E", accent="#F59E0B", positive="#15803D")
    ui.add_head_html("""
        <meta name="theme-color" content="#f7f8fc">
        <style>
          :root { --ink: #172033; --muted: #667085; --line: #e7e9f2; --surface: #ffffff; }
          body { background: #f7f8fc; color: var(--ink); font-family: Inter, ui-sans-serif, system-ui, sans-serif; }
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
          @media (max-width: 720px) {
            .page-shell { width: min(100% - 20px, 1180px); }
            .desktop-label { display: none; }
            .nav-button { min-width: 42px !important; padding-inline: 8px !important; }
            .nav-button .q-btn__content > span:not(.q-icon) { display: none; }
            .week-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
          }
          @media (max-width: 1100px) and (min-width: 721px) { .week-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
          @media (max-width: 480px) { .week-grid { grid-template-columns: 1fr; } }
        </style>
    """)


def shell(active: str, title: str, subtitle: str, user=None) -> None:
    ui.timer(0.05, lambda: ui.run_javascript("window.scrollTo({top: 0, behavior: 'instant'})"), once=True)
    with ui.header().classes("bg-white/95 text-slate-900 border-b border-slate-200 backdrop-blur"):
        with ui.row().classes("page-shell min-h-16 items-center justify-between"):
            with ui.row().classes("items-center gap-3"):
                with ui.element("div").classes("h-10 w-10 rounded-xl bg-indigo-600 text-white flex items-center justify-center"):
                    ui.icon("restaurant", size="23px")
                with ui.column().classes("gap-0"):
                    ui.label("Nourish Plan").classes("text-lg font-black leading-tight")
                    ui.label("Meal rules, made practical").classes("text-[11px] subtle desktop-label")
            with ui.row().classes("items-center gap-1"):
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
                for label, path, icon, key in role_items.get(user.role if user else "patient", []):
                    props = "unelevated" if key == active else "flat"
                    color = "primary" if key == active else "grey-8"
                    ui.button(label, icon=icon, on_click=lambda p=path: ui.navigate.to(p)) \
                        .props(f"{props} no-caps color={color}").classes("px-3 nav-button")
                if user:
                    ui.button(user.full_name, icon="account_circle", on_click=lambda: ui.navigate.to("/profile")) \
                        .props("flat no-caps color=grey-8").classes("desktop-label")
    with ui.column().classes("page-shell gap-1 pt-8 pb-5"):
        workspace = {
            "patient": "PATIENT WORKSPACE", "today": "PATIENT WORKSPACE",
            "week": "PATIENT WORKSPACE", "plan": "PATIENT WORKSPACE",
            "wellness": "PATIENT WORKSPACE",
            "nutritionist": "NUTRITIONIST WORKSPACE", "admin": "ADMIN WORKSPACE",
        }.get(active, "NOURISH PLAN")
        ui.label(workspace).classes("eyebrow")
        ui.label(title).classes("text-3xl sm:text-4xl font-black tracking-tight")
        ui.label(subtitle).classes("text-base subtle max-w-3xl")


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
