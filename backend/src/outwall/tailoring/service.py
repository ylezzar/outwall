"""Service orchestration for Slice 4 resume tailoring sessions and Dossier learning."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from outwall.config import Settings
from outwall.models import Company, Job, TailorSession, User, UserJobState
from outwall.schemas import (
    CandidateHeaderInput,
    DossierAppendRequest,
    InterviewPrepNotes,
    NonExperienceGuardrail,
    SkillCategory,
    TailoredResumeContent,
    TailorGapAnswerInput,
    TailorGapAnswerRecord,
    TailorGapQuestion,
    TailorSessionConfirmRequest,
    TailorSessionCreateRequest,
    TailorSessionResponse,
    VerifiedFact,
)
from outwall.services.dossier import append_to_dossier, get_dossier
from outwall.services.scoring import _dossier_to_scoring_input
from outwall.tailoring.compiler import (
    ResumePageLimitError,
    TypstCompileError,
    compile_one_page_resume,
    load_local_candidate_header,
    resolve_candidate_header,
)
from outwall.tailoring.guardrails import (
    enforce_tailored_guardrails,
    filter_extracted_gaps,
)
from outwall.tailoring.llm import TailorLlmClient
from outwall.tailoring.prompts import (
    compute_unused_dossier_inventory,
    has_unused_dossier_material,
)


def _apply_dossier_learning(
    session: Session,
    *,
    user_id: str,
    answers: list[TailorGapAnswerRecord],
) -> None:
    """Persist user-opted confirmed skills and non-experience guardrails into Dossier."""
    skills_to_add: list[str] = []
    facts_to_add: list[VerifiedFact] = []
    guardrails_to_add: list[NonExperienceGuardrail] = []

    for ans in answers:
        if ans.status == "confirmed" and ans.save_to_dossier:
            skills_to_add.append(ans.skill)
            if ans.user_context:
                facts_to_add.append(
                    VerifiedFact(
                        category="confirmed_skill",
                        statement=f"{ans.skill}: {ans.user_context}",
                        tags=[ans.skill],
                        source="tailor_studio",
                    )
                )
        elif ans.status == "none" and ans.remember_non_experience:
            guardrails_to_add.append(
                NonExperienceGuardrail(
                    skill=ans.skill,
                    keywords=[ans.skill],
                    reason="Marked as non-experience in Tailoring Studio",
                    require_mandatory_context=True,
                    do_not_claim=True,
                    do_not_ask_again=True,
                )
            )

    if not skills_to_add and not facts_to_add and not guardrails_to_add:
        return

    append_payload = DossierAppendRequest(
        skills=(
            [SkillCategory(category="Confirmed Skills", items=skills_to_add)]
            if skills_to_add
            else []
        ),
        verified_facts=facts_to_add,
        non_experience_guardrails=guardrails_to_add,
    )
    append_to_dossier(session, user_id, append_payload)


def _generate_and_compile(
    db: Session,
    *,
    tailor_session: TailorSession,
    job: Job,
    company_name: str,
    resume_angle: str | None,
    answers: list[TailorGapAnswerRecord],
    llm_client: TailorLlmClient,
    settings: Settings,
    user_display_name: str | None,
    candidate_header_override: CandidateHeaderInput | None,
) -> TailorSession:
    dossier = get_dossier(db, tailor_session.user_id)
    dossier_input, _work_auth, _guardrails = _dossier_to_scoring_input(dossier)

    tailor_session.status = "generating"
    tailor_session.error_message = None
    tailor_session.updated_at = datetime.now(UTC)
    db.commit()

    try:
        drafted = llm_client.draft_tailored_resume(
            job=job,
            company_name=company_name,
            dossier=dossier_input,
            answers=answers,
            resume_angle=resume_angle,
        )
        guarded = enforce_tailored_guardrails(drafted, dossier_input, answers)
        resume_content = TailoredResumeContent(
            headline=guarded.headline,
            summary=guarded.summary,
            skill_groups=guarded.skill_groups,
            experience_sections=guarded.experience_sections,
            education=guarded.education,
            publications=guarded.publications,
            education_lines=guarded.education_lines,
        )
        interview_prep = InterviewPrepNotes(
            matched_keywords=guarded.matched_keywords,
            gap_talking_points=guarded.gap_talking_points,
        )

        stored_header = load_local_candidate_header(
            tailor_session.user_id, settings.tailor_output_dir
        )
        header = resolve_candidate_header(
            settings,
            user_display_name=user_display_name,
            override=candidate_header_override,
            stored_header=stored_header,
        )
        compiled = compile_one_page_resume(
            session_id=tailor_session.id,
            content=resume_content,
            candidate_header=header,
            output_root=settings.tailor_output_dir,
            typst_bin=settings.typst_bin,
            max_attempts=settings.tailor_max_compile_attempts,
        )
        final_compiled = compiled
        final_interview_prep = interview_prep
        total_attempts = compiled.compile_attempts

        if (
            settings.tailor_max_expansion_passes > 0
            and final_compiled.page_count == 1
            and not final_compiled.dropped_bullets
            and final_compiled.page_fill_ratio < settings.tailor_target_min_fill_ratio
        ):
            data_path = final_compiled.pdf_path.parent / "resume_data.json"
            snapshot = (
                final_compiled.pdf_path.read_bytes(),
                final_compiled.typst_path.read_bytes(),
                data_path.read_bytes(),
            )

            def _restore_snapshot() -> None:
                final_compiled.pdf_path.write_bytes(snapshot[0])
                final_compiled.typst_path.write_bytes(snapshot[1])
                data_path.write_bytes(snapshot[2])

            for _ in range(settings.tailor_max_expansion_passes):
                if (
                    final_compiled.dropped_bullets
                    or final_compiled.page_fill_ratio >= settings.tailor_target_min_fill_ratio
                ):
                    break
                unused_inventory = compute_unused_dossier_inventory(
                    dossier_input,
                    final_compiled.rendered_content,
                    answers,
                )
                if not has_unused_dossier_material(unused_inventory):
                    break

                try:
                    expanded_draft = llm_client.expand_tailored_resume(
                        job=job,
                        company_name=company_name,
                        dossier=dossier_input,
                        answers=answers,
                        current_content=final_compiled.rendered_content,
                        page_fill_ratio=final_compiled.page_fill_ratio,
                        remaining_pt=final_compiled.remaining_pt,
                        unused_inventory=unused_inventory,
                        resume_angle=resume_angle,
                    )
                    expanded_guarded = enforce_tailored_guardrails(
                        expanded_draft, dossier_input, answers
                    )
                    expanded_content = TailoredResumeContent(
                        headline=expanded_guarded.headline,
                        summary=expanded_guarded.summary,
                        skill_groups=expanded_guarded.skill_groups,
                        experience_sections=expanded_guarded.experience_sections,
                        education=expanded_guarded.education,
                        publications=expanded_guarded.publications,
                        education_lines=expanded_guarded.education_lines,
                    )
                    expanded_prep = InterviewPrepNotes(
                        matched_keywords=expanded_guarded.matched_keywords,
                        gap_talking_points=expanded_guarded.gap_talking_points,
                    )
                    candidate = compile_one_page_resume(
                        session_id=tailor_session.id,
                        content=expanded_content,
                        candidate_header=header,
                        output_root=settings.tailor_output_dir,
                        typst_bin=settings.typst_bin,
                        max_attempts=settings.tailor_max_compile_attempts,
                    )
                    total_attempts += candidate.compile_attempts
                    if (
                        candidate.page_count == 1
                        and not candidate.dropped_bullets
                        and candidate.page_fill_ratio > final_compiled.page_fill_ratio
                    ):
                        final_compiled = candidate
                        final_interview_prep = expanded_prep
                        snapshot = (
                            final_compiled.pdf_path.read_bytes(),
                            final_compiled.typst_path.read_bytes(),
                            data_path.read_bytes(),
                        )
                    else:
                        _restore_snapshot()
                        break
                except Exception:
                    _restore_snapshot()
                    break
    except (TypstCompileError, ResumePageLimitError, Exception) as exc:
        tailor_session.status = "failed"
        tailor_session.error_message = str(exc)
        tailor_session.updated_at = datetime.now(UTC)
        db.commit()
        db.refresh(tailor_session)
        return tailor_session

    now = datetime.now(UTC)
    tailor_session.tailored_content_json = final_compiled.rendered_content.model_dump(mode="json")
    tailor_session.interview_prep_json = final_interview_prep.model_dump(mode="json")
    tailor_session.pdf_path = str(final_compiled.pdf_path)
    tailor_session.typst_path = str(final_compiled.typst_path)
    tailor_session.pdf_filename = final_compiled.pdf_filename
    tailor_session.page_count = final_compiled.page_count
    tailor_session.compile_attempts = total_attempts
    tailor_session.error_message = None
    tailor_session.status = "completed"
    tailor_session.updated_at = now
    db.commit()
    db.refresh(tailor_session)
    return tailor_session


def create_tailor_session(
    db: Session,
    *,
    user_id: str,
    job_id: str,
    payload: TailorSessionCreateRequest,
    settings: Settings,
    http_client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> TailorSession:
    """Start a resume tailoring session: extract/filter up to 5 JD gaps or auto-compile."""
    job = db.get(Job, job_id)
    if job is None:
        raise LookupError(f"Job '{job_id}' not found.")

    if not (job.description_text and job.description_text.strip()):
        raise ValueError(
            f"Job '{job_id}' has no description_text; cannot extract gaps or tailor resume."
        )

    dossier = get_dossier(db, user_id)
    if dossier is None:
        raise ValueError("Candidate Dossier must be configured before tailoring a resume.")

    llm_client = TailorLlmClient.from_settings(
        settings,
        provider_override=payload.provider,
        model_override=payload.model,
        http_client=http_client,
        sleep_fn=sleep_fn,
    )

    company = db.get(Company, job.company_id)
    company_name = company.name if company else job.company_id
    state = db.scalar(
        select(UserJobState).where(
            UserJobState.user_id == user_id,
            UserJobState.job_id == job_id,
        )
    )
    resume_angle = state.resume_angle if state else None
    dossier_input, _work_auth, _guardrails = _dossier_to_scoring_input(dossier)

    extracted = llm_client.extract_gaps(
        job=job,
        company_name=company_name,
        dossier=dossier_input,
        resume_angle=resume_angle,
    )
    gap_questions = filter_extracted_gaps(
        extracted.gaps,
        dossier_input,
        max_questions=settings.tailor_max_questions,
    )

    now = datetime.now(UTC)
    tailor_session = TailorSession(
        user_id=user_id,
        job_id=job_id,
        status="awaiting_gap_answers" if gap_questions else "generating",
        provider=llm_client.provider_name,
        model=llm_client.model_name,
        gap_questions_json=[q.model_dump(mode="json") for q in gap_questions],
        gap_answers_json=[],
        created_at=now,
        updated_at=now,
    )
    db.add(tailor_session)
    db.commit()
    db.refresh(tailor_session)

    if gap_questions:
        return tailor_session

    user = db.get(User, user_id)
    return _generate_and_compile(
        db,
        tailor_session=tailor_session,
        job=job,
        company_name=company_name,
        resume_angle=resume_angle,
        answers=[],
        llm_client=llm_client,
        settings=settings,
        user_display_name=user.display_name if user else None,
        candidate_header_override=payload.candidate_header,
    )


def confirm_tailor_session(
    db: Session,
    *,
    user_id: str,
    session_id: str,
    payload: TailorSessionConfirmRequest,
    settings: Settings,
    http_client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> TailorSession:
    """Apply user gap answers, learn opted-in Dossier updates, and compile 1-page PDF."""
    tailor_session = get_tailor_session(db, user_id=user_id, session_id=session_id)
    if tailor_session is None:
        raise LookupError(f"Tailor session '{session_id}' not found.")

    if tailor_session.status == "completed":
        return tailor_session
    if tailor_session.status == "generating":
        raise RuntimeError(f"Tailor session '{session_id}' is currently generating.")

    job = db.get(Job, tailor_session.job_id)
    if job is None:
        raise LookupError(f"Job '{tailor_session.job_id}' not found.")

    questions = [
        TailorGapQuestion.model_validate(item)
        for item in (tailor_session.gap_questions_json or [])
    ]
    question_by_id = {q.id: q for q in questions}

    answer_by_qid: dict[str, TailorGapAnswerInput] = {}
    for ans in payload.answers:
        if ans.question_id not in question_by_id:
            raise ValueError(f"Unknown gap question_id '{ans.question_id}' for session.")
        answer_by_qid[ans.question_id] = ans

    recorded_answers: list[TailorGapAnswerRecord] = []
    for q in questions:
        raw_ans = answer_by_qid.get(q.id)
        if raw_ans is None:
            continue
        recorded_answers.append(
            TailorGapAnswerRecord(
                question_id=q.id,
                skill=q.skill,
                status=raw_ans.status,
                user_context=raw_ans.user_context,
                save_to_dossier=raw_ans.save_to_dossier,
                remember_non_experience=raw_ans.remember_non_experience,
            )
        )

    _apply_dossier_learning(db, user_id=user_id, answers=recorded_answers)

    tailor_session.gap_answers_json = [
        item.model_dump(mode="json") for item in recorded_answers
    ]
    tailor_session.updated_at = datetime.now(UTC)
    db.commit()

    llm_client = TailorLlmClient.from_settings(
        settings,
        provider_override=tailor_session.provider,
        model_override=tailor_session.model,
        http_client=http_client,
        sleep_fn=sleep_fn,
    )
    company = db.get(Company, job.company_id)
    company_name = company.name if company else job.company_id
    state = db.scalar(
        select(UserJobState).where(
            UserJobState.user_id == user_id,
            UserJobState.job_id == job.id,
        )
    )
    user = db.get(User, user_id)

    return _generate_and_compile(
        db,
        tailor_session=tailor_session,
        job=job,
        company_name=company_name,
        resume_angle=state.resume_angle if state else None,
        answers=recorded_answers,
        llm_client=llm_client,
        settings=settings,
        user_display_name=user.display_name if user else None,
        candidate_header_override=payload.candidate_header,
    )


def get_tailor_session(
    db: Session,
    *,
    user_id: str,
    session_id: str,
) -> TailorSession | None:
    """Return a user-scoped TailorSession or None."""
    return db.scalar(
        select(TailorSession).where(
            TailorSession.id == session_id,
            TailorSession.user_id == user_id,
        )
    )


def list_job_tailor_sessions(
    db: Session,
    *,
    user_id: str,
    job_id: str,
) -> list[TailorSession]:
    """Return newest-first tailor sessions for a job owned by the active user."""
    job = db.get(Job, job_id)
    if job is None:
        raise LookupError(f"Job '{job_id}' not found.")

    return list(
        db.scalars(
            select(TailorSession)
            .where(
                TailorSession.user_id == user_id,
                TailorSession.job_id == job_id,
            )
            .order_by(TailorSession.created_at.desc(), TailorSession.id.desc())
        ).all()
    )


def tailor_session_to_response(session: TailorSession) -> TailorSessionResponse:
    """Serialize TailorSession ORM row into its public REST schema."""
    from pathlib import Path

    pdf_ready = bool(
        session.status == "completed"
        and session.page_count == 1
        and session.pdf_path
        and Path(session.pdf_path).is_file()
    )
    tailored_content: Any = (
        TailoredResumeContent.model_validate(session.tailored_content_json)
        if session.tailored_content_json
        else None
    )
    interview_prep: Any = (
        InterviewPrepNotes.model_validate(session.interview_prep_json)
        if session.interview_prep_json
        else None
    )

    return TailorSessionResponse(
        id=session.id,
        user_id=session.user_id,
        job_id=session.job_id,
        status=session.status,  # type: ignore[arg-type]
        provider=session.provider,
        model=session.model,
        gap_questions=[
            TailorGapQuestion.model_validate(q) for q in (session.gap_questions_json or [])
        ],
        gap_answers=[
            TailorGapAnswerRecord.model_validate(a) for a in (session.gap_answers_json or [])
        ],
        tailored_content=tailored_content,
        interview_prep=interview_prep,
        pdf_filename=session.pdf_filename,
        pdf_ready=pdf_ready,
        page_count=session.page_count,
        compile_attempts=session.compile_attempts,
        error_message=session.error_message,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )
