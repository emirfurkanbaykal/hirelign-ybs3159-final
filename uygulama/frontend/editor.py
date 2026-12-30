"""The "Review and edit" tab: the parsed CV as a form the person can correct.

Nothing the person types touches the session's CV until a button is pressed. The whole form is
one ``st.form``: typing, adding or removing rows does not rerun the page, and nothing is sent
anywhere. A press of "Save changes" or "Confirm & Continue" turns what was typed into a CV with
``frontend.cv_edit.build_cv``; only if that works (every rule of the backend is met) the CV in
the session is replaced. If it does not work, the session keeps the CV it had and the person is
told what to fix.
"""

from typing import Any, cast

import streamlit as st

from frontend import cv_edit, flow, markdown
from frontend.cv_edit import FieldSpec, SectionSpec

SHORT_FIELD_COLUMNS = 2


def _state() -> flow.State:
    return cast(flow.State, st.session_state)


def render_editor() -> None:
    state = _state()
    cv = flow.parsed_cv(state)
    if cv is None:
        st.info("Nothing to review yet. Upload a CV and press Parse CV.")
        return

    source = state.get(flow.PARSED_FROM) or "your CV"
    st.caption(f"Parsed from {markdown.escape(str(source))}")
    if flow.cv_reviewed(state):
        st.badge("Confirmed", icon=":material/check:", color="green")
    else:
        st.badge("Not confirmed yet", icon=":material/edit:", color="orange")
    st.write(
        "Check what was read from your CV. Correct a mistake, add what is missing, then press "
        "**Confirm & Continue**. Nothing changes until you press a button."
    )
    _show_feedback(flow.edit_feedback(state))

    _pdf_option(cv)

    generation = flow.edit_generation(state)
    draft = cv_edit.draft_from_cv(cv)
    with st.form(f"cv_editor_{generation}", border=False):
        edits = _fields(draft, generation)
        save_col, confirm_col, _ = st.columns([1, 1, 2])
        saved = save_col.form_submit_button(
            "Save changes", icon=":material/save:", use_container_width=True
        )
        confirmed = confirm_col.form_submit_button(
            "Confirm & Continue",
            type="primary",
            icon=":material/arrow_forward:",
            use_container_width=True,
        )
    if saved or confirmed:
        _submit(cv, edits, confirmed)

    if st.button("Discard unsaved changes", type="tertiary", icon=":material/undo:"):
        flow.discard_edits(state)
        st.rerun()


def _remember_references_choice() -> None:
    """Runs before the page does: what the box says is what the PDF will do."""
    state = _state()
    flow.set_include_references(state, bool(state.get(flow.REFERENCES_BOX)))


def _pdf_option(cv: dict[str, Any]) -> None:
    """The one choice about the PDF, outside the form so that it counts at once.

    Shown only when the CV has references. The box is a view of ``flow.include_references``: it is
    set from it on every run, so the choice survives a run in which the box was not drawn.
    """
    if not flow.has_references(cv):
        return
    state = _state()
    state[flow.REFERENCES_BOX] = flow.include_references(state)
    st.checkbox(
        "Include references in the PDF",
        key=flow.REFERENCES_BOX,
        on_change=_remember_references_choice,
        help="Your references are printed exactly as you wrote them, at the end of the PDF.",
    )


def _show_feedback(feedback: dict[str, Any] | None) -> None:
    if feedback is None:
        return
    st.success(str(feedback.get("message", "Saved.")))
    warnings = [item for item in feedback.get("warnings", []) if isinstance(item, str)]
    if warnings:
        st.warning("**Worth a second look**\n\n" + markdown.bullets(warnings))


def _submit(current: dict[str, Any], edits: dict[str, Any], confirmed: bool) -> None:
    state = _state()
    result = cv_edit.build_cv(edits)
    if result.cv is None:
        st.error(
            "Your changes were not saved. Please fix this first:\n\n"
            + markdown.bullets(result.errors)
        )
        return
    changed = flow.save_cv_edits(state, result.cv)
    if changed:
        parts = ", ".join(cv_edit.changed_sections(current, result.cv))
        message = f"Saved. Changed: {parts}."
    else:
        message = "No changes to save."
    if confirmed:
        flow.confirm_review(state)
        message += " Your CV is confirmed: continue with the job description."
    flow.tell_after_save(state, message, result.warnings)
    st.rerun()


# === the form =========================================================================


def _key(generation: int, *parts: object) -> str:
    return "_".join(["ed", str(generation), *(str(part) for part in parts)])


def _fields(draft: dict[str, Any], generation: int) -> dict[str, Any]:
    edits: dict[str, Any] = {}

    st.subheader("Contact")
    contact: dict[str, str] = {}
    columns = st.columns(SHORT_FIELD_COLUMNS)
    for position, item in enumerate(cv_edit.CONTACT_FIELDS):
        contact[item.key] = columns[position % SHORT_FIELD_COLUMNS].text_input(
            item.label,
            value=draft["contact"][item.key],
            key=_key(generation, "contact", item.key),
            max_chars=cv_edit.MAX_TEXT_CHARS,
        )
    edits["contact"] = contact

    st.subheader("Summary")
    st.caption("One point per line makes a bulleted summary; a single paragraph stays a paragraph.")
    edits["summary"] = st.text_area(
        "Summary",
        value=draft["summary"],
        key=_key(generation, "summary"),
        height=130,
        max_chars=cv_edit.MAX_TEXT_CHARS,
        label_visibility="collapsed",
    )

    st.subheader("Skills")
    edits["skills"] = _skills(draft, generation)
    edits[cv_edit.SKILL_GROUPS_DRAFT] = _skill_groups(draft, generation)

    for spec in cv_edit.SECTIONS:
        edits[spec.key] = _section(spec, draft[spec.key], generation)
    edits[cv_edit.EXTRA] = draft[cv_edit.EXTRA]  # which optional keys the CV had
    return edits


def _skill_groups(draft: dict[str, Any], generation: int) -> list[dict[str, Any]]:
    st.markdown("**Skill groups** (optional)")
    st.caption(
        "Group the technical skills under headings, for example Languages or Tools. The list "
        "above is the truth: a skill you removed from it leaves its group, and a new skill "
        "typed in a group is added to the list."
    )
    groups: list[dict[str, Any]] = draft[cv_edit.SKILL_GROUPS_DRAFT]
    edited: list[dict[str, Any]] = []
    for position, group in enumerate([*groups, {"name": "", "skills": []}]):
        is_new = position == len(groups)
        if is_new:
            title = "Add a skill group"
        else:
            title = f"{position + 1}. {markdown.escape(group['name'] or '(no name yet)', limit=80)}"
        with st.expander(title, expanded=not is_new and len(groups) <= 3):
            values: dict[str, Any] = {
                "name": st.text_input(
                    "Group name",
                    value=group["name"],
                    key=_key(generation, "skill_groups", position, "name"),
                    max_chars=cv_edit.MAX_TEXT_CHARS,
                ),
                "skills": st.text_area(
                    "Skills (one per line)",
                    value=cv_edit.lines_to_text(group["skills"]),
                    key=_key(generation, "skill_groups", position, "skills"),
                    height=100,
                ),
            }
            if not is_new:
                values[cv_edit.REMOVE] = st.checkbox(
                    "Remove this group", key=_key(generation, "skill_groups", position, "remove")
                )
        edited.append(values)
    return edited


def _skills(draft: dict[str, Any], generation: int) -> dict[str, Any]:
    st.caption(
        "Add a skill in the empty row at the end. Select a row and press Delete to remove it."
    )
    skills: dict[str, Any] = {}
    columns = st.columns(2)
    for column, (key, title) in zip(columns, cv_edit.SKILL_LISTS, strict=True):
        with column:
            st.markdown(f"**{title}**")
            rows = cv_edit.skill_rows(draft["skills"][key]) or [{cv_edit.SKILL_COLUMN: ""}]
            skills[key] = st.data_editor(
                rows,
                num_rows="dynamic",
                hide_index=True,
                placeholder="Type a skill",
                key=_key(generation, "skills", key),
                column_config={
                    cv_edit.SKILL_COLUMN: st.column_config.TextColumn(
                        cv_edit.SKILL_COLUMN, max_chars=cv_edit.MAX_SKILL_CHARS
                    )
                },
            )
    return skills


def _section(
    spec: SectionSpec, entries: list[dict[str, Any]], generation: int
) -> list[dict[str, Any]]:
    st.subheader(spec.title)
    if spec.key == "references":
        st.caption(
            "Other people's details. They are never sent to the AI that rewrites your CV and "
            "never logged."
        )
    edited: list[dict[str, Any]] = []
    blank = {item.key: ([] if item.kind == "lines" else "") for item in spec.fields}
    for position, entry in enumerate([*entries, blank]):
        is_new = position == len(entries)
        if is_new:
            title = f"Add a {spec.singular}"
        else:
            title = f"{position + 1}. {markdown.escape(cv_edit.headline(entry, spec), limit=80)}"
        with st.expander(title, expanded=not is_new and len(entries) <= 3):
            values = _entry_fields(spec, entry, generation, position)
            if not is_new:
                values[cv_edit.EXTRA] = entry.get(cv_edit.EXTRA, [])
                values[cv_edit.REMOVE] = st.checkbox(
                    "Remove this entry", key=_key(generation, spec.key, position, "remove")
                )
        edited.append(values)
    return edited


def _entry_fields(
    spec: SectionSpec, entry: dict[str, Any], generation: int, position: int
) -> dict[str, Any]:
    values: dict[str, Any] = {}
    short = [item for item in spec.fields if item.kind in {"text", "date"}]
    columns = st.columns(SHORT_FIELD_COLUMNS)
    for index, item in enumerate(short):
        values[item.key] = columns[index % SHORT_FIELD_COLUMNS].text_input(
            item.label,
            value=entry[item.key],
            key=_key(generation, spec.key, position, item.key),
            max_chars=cv_edit.MAX_TEXT_CHARS,
            help="Format: YYYY-MM, or Present" if item.kind == "date" else None,
        )
    for item in spec.fields:
        if item.kind in {"long", "lines"}:
            values[item.key] = _text_area(item, entry[item.key], generation, spec, position)
    return values


def _text_area(
    item: FieldSpec, value: Any, generation: int, spec: SectionSpec, position: int
) -> str:
    text = cv_edit.lines_to_text(value) if item.kind == "lines" else value
    return st.text_area(
        item.label,
        value=text,
        key=_key(generation, spec.key, position, item.key),
        height=140 if item.kind == "lines" else 100,
    )
