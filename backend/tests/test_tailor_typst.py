"""Offline Typst compilation, 1-page gate, compaction, and gitignore tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from pypdf import PdfReader

from outwall.schemas import (
    CandidateHeaderInput,
    EducationEntry,
    TailoredExperienceSection,
    TailoredResumeContent,
    TailoredSkillGroup,
)
from outwall.tailoring.compiler import (
    ResumePageLimitError,
    TypstCompileError,
    build_pdf_filename,
    compile_one_page_resume,
    escape_typst,
)


def test_typst_compiles_one_page_pdf_with_special_characters(tmp_path: Path) -> None:
    content = TailoredResumeContent(
        headline="Staff C++ & TCP/IP Systems Engineer",
        summary="Built low-latency packet pipelines ($200k+ budget, [10Gbps], #1 reliability).",
        skill_groups=[
            TailoredSkillGroup(category="Languages & Protocols", items=["C++", "TCP/IP", "CI/CD"]),
            TailoredSkillGroup(category="Tools", items=["Wireshark", "Linux", "AT&T Syntax"]),
        ],
        experience_sections=[
            TailoredExperienceSection(
                organization="CoreNet @ Scale",
                role="Principal Systems Engineer",
                period="2021 - Present",
                bullets=[
                    "Architected C++ forwarding engine handling [10M] packets/sec.",
                    "Automated CI/CD diagnostics using Wireshark.",
                ],
            )
        ],
        education_lines=["B.Sc. Electrical & Computer Engineering"],
    )
    result = compile_one_page_resume(
        session_id="sess-special-chars",
        content=content,
        candidate_header=CandidateHeaderInput(
            full_name="Alex Rivera",
            email="alex@example.com",
            phone="+1 604-555-0100",
            location="Vancouver, BC",
        ),
        output_root=tmp_path,
    )

    assert result.page_count == 1
    assert result.compile_attempts == 1
    assert result.pdf_filename == "Alex_Rivera_Resume.pdf"
    assert result.pdf_path.is_file()
    raw = result.pdf_path.read_bytes()
    assert raw.startswith(b"%PDF-")
    assert len(PdfReader(str(result.pdf_path)).pages) == 1
    assert escape_typst("C++ [10Gbps] $200 #1") == r"C++ \[10Gbps\] \$200 \#1"
    assert build_pdf_filename("  Jane   O'Connor ") == "Jane_O_Connor_Resume.pdf"


def test_typst_overflow_triggers_compaction_retry_to_one_page(tmp_path: Path) -> None:
    verbose_bullets = [
        (
            f"Engineered distributed packet processing pipeline stage {i} across "
            "multi-region Linux clusters with deterministic telemetry, zero-copy DMA rings, "
            "automated fault isolation, and continuous regression verification."
        )
        for i in range(1, 7)
    ]
    sections = [
        TailoredExperienceSection(
            organization=f"Network Corp {idx}",
            role="Senior Systems Engineer",
            period=f"201{idx} - 202{idx}",
            bullets=verbose_bullets,
        )
        for idx in range(1, 6)
    ]
    content = TailoredResumeContent(
        headline="Staff Systems & Networking Engineer",
        summary=" ".join(["Extensive systems and packet engineering leadership."] * 10),
        skill_groups=[
            TailoredSkillGroup(
                category="Systems",
                items=["C++", "Linux", "DPDK", "TCP/IP", "Wireshark", "Rust"],
            )
        ],
        experience_sections=sections,
        education_lines=["M.Sc. Computer Science", "B.Sc. Computer Engineering"],
    )

    result = compile_one_page_resume(
        session_id="sess-overflow-compact",
        content=content,
        candidate_header=CandidateHeaderInput(full_name="Jane Doe", email="jane@example.com"),
        output_root=tmp_path,
        max_attempts=3,
    )
    assert result.page_count == 1
    assert result.compile_attempts >= 2
    assert len(PdfReader(str(result.pdf_path)).pages) == 1


def test_irreducible_overflow_never_leaves_multipage_pdf(tmp_path: Path) -> None:
    huge_bullets = [
        (
            f"Detailed architectural initiative {i} covering multi-datacenter kernel bypass, "
            "telemetry ingestion, hardware offload diagnostics, cross-functional protocol "
            "compliance, and production incident response across global edge regions."
        )
        for i in range(1, 5)
    ]
    sections = [
        TailoredExperienceSection(
            organization=f"Enterprise {idx}",
            role="Staff Systems Architect",
            period=f"201{idx} - 202{idx}",
            bullets=huge_bullets,
        )
        for idx in range(1, 35)
    ]
    content = TailoredResumeContent(
        headline="Principal Systems Architect",
        summary="Broad distributed systems background.",
        skill_groups=[TailoredSkillGroup(category="Core", items=["C++", "DPDK", "Linux"])],
        experience_sections=sections,
        education_lines=["Ph.D. Computer Science"],
    )

    with pytest.raises(ResumePageLimitError):
        compile_one_page_resume(
            session_id="sess-irreducible",
            content=content,
            candidate_header=CandidateHeaderInput(full_name="Jane Doe"),
            output_root=tmp_path,
            max_attempts=3,
        )

    assert not (tmp_path / "sess-irreducible" / "resume.pdf").exists()


def test_missing_typst_binary_raises_clear_error(tmp_path: Path) -> None:
    content = TailoredResumeContent(
        headline="Systems Engineer",
        summary="Linux and C++ systems work.",
    )
    with pytest.raises(TypstCompileError, match="not found"):
        compile_one_page_resume(
            session_id="sess-missing-bin",
            content=content,
            candidate_header=CandidateHeaderInput(full_name="Jane Doe"),
            output_root=tmp_path,
            typst_bin="nonexistent-typst-binary-xyz",
        )


def test_data_resumes_is_gitignored() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    proc = subprocess.run(
        ["git", "check-ignore", "-q", "data/resumes/test-session/resume.pdf"],
        cwd=repo_root,
        check=False,
    )
    assert proc.returncode == 0


def test_typst_reference_layout_unicode_normalization_and_six_bullets(tmp_path: Path) -> None:
    content = TailoredResumeContent(
        headline="Staff Systems & Network Engineer",
        summary=(
            "Built low\u2011latency kernel\u2011bypass packet planes\u00a0and telemetry "
            "pipelines\u200b across distributed Linux fleets."
        ),
        skill_groups=[
            TailoredSkillGroup(
                category="Systems & Networking",
                items=["C++", "DPDK", "eBPF", "Linux"],
            ),
            TailoredSkillGroup(category="Protocols", items=["TCP/IP", "QUIC", "BGP"]),
        ],
        experience_sections=[
            TailoredExperienceSection(
                organization="CoreNet Labs",
                role="Senior Systems Engineer",
                location="Vancouver, BC",
                period="Jan 2022 - Dec 2025",
                bullets=[
                    f"Delivered low\u2011latency dataplane milestone {i} across Linux clusters."
                    for i in range(1, 7)
                ],
            ),
            TailoredExperienceSection(
                organization="EdgeWave Systems",
                role="Network Software Engineer",
                location="Toronto, ON",
                period="May 2019 - Dec 2021",
                bullets=[
                    "Built automated BGP route-health validators in Python and Go.",
                    "Reduced failover convergence time across edge PoPs.",
                ],
            ),
        ],
        education=[
            EducationEntry(
                degree="M.A.Sc. Electrical and Computer Engineering",
                institution="Pacific Institute of Technology",
                location="Vancouver, BC",
                period="2017 - 2019",
                note="Thesis: Programmable Packet Scheduling in Linux Kernel Datapaths",
            ),
            EducationEntry(
                degree="B.Sc. Computer Engineering",
                institution="Lakeshore University",
                location="Waterloo, ON",
                period="2013 - 2017",
            ),
        ],
        publications=[
            'Rivera, A., et al. "Packet Pacing on Commodity NICs." NetSys Conf, 2019.'
        ],
    )
    result = compile_one_page_resume(
        session_id="sess-ref-layout",
        content=content,
        candidate_header=CandidateHeaderInput(
            full_name="Alex Rivera",
            location="Vancouver, BC",
            phone="+1-555-010-2222",
            email="alex@example.com",
            linkedin="linkedin.com/in/alex-rivera",
        ),
        output_root=tmp_path,
    )

    assert result.page_count == 1
    assert result.compile_attempts == 1
    data_text = (tmp_path / "sess-ref-layout" / "resume_data.json").read_text(encoding="utf-8")
    assert "\u2011" not in data_text
    assert "\u00a0" not in data_text
    assert "\u200b" not in data_text
    assert "low-latency kernel-bypass" in data_text

    reader = PdfReader(str(result.pdf_path))
    assert len(reader.pages) == 1
    extracted = reader.pages[0].extract_text() or ""
    assert "low-latency" in extracted
    assert "CoreNet Labs, Vancouver, BC" in extracted
    assert "Pacific Institute of Technology" in extracted
    assert "Publications" in extracted
    assert "milestone 6" in extracted
