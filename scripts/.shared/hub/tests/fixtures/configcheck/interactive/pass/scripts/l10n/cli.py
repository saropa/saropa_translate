"""Synthetic l10n menu whose defaults never start translation."""
ACTIONS = {"2": preview_translate_prompts}


def menu(gaps, scope):
    default = "1" if gaps else "0"
    choice = prompt_choice("Choose an action", default=default)
    if choice == "1":
        run_audit()
    elif choice == "3":
        run_translate_action(scope, confirmed=True)


def preview_menu():
    return prompt_choice("Preview", default_choice="2")
