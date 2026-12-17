#let data = json("resume_data.json")
#let layout = data.layout

#let accent = rgb("#111827")
#let muted = rgb("#374151")
#let rule-color = rgb("#9ca3af")

#set page(
  paper: "us-letter",
  margin: (
    top: layout.margin_top_in * 1in,
    bottom: layout.margin_bottom_in * 1in,
    left: layout.margin_x_in * 1in,
    right: layout.margin_x_in * 1in,
  ),
)

#set text(
  font: ("Helvetica Neue", "Arial", "Liberation Sans", "DejaVu Sans", "New Computer Modern"),
  size: layout.font_pt * 1pt,
  fill: accent,
  hyphenate: false,
)

#set par(
  justify: false,
  leading: layout.leading_em * 1em,
  spacing: layout.par_spacing_em * 1em,
)

#set list(
  tight: true,
  indent: 0.55em,
  body-indent: 0.45em,
  spacing: layout.bullet_spacing_em * 1em,
)

#let section(title) = block(
  above: layout.section_gap_em * 1em,
  below: 0.55em,
  sticky: true,
  breakable: false,
)[
  #text(size: (layout.font_pt + 1.1) * 1pt, weight: "bold", fill: accent)[#title]
  #v(-0.62em)
  #line(length: 100%, stroke: 0.6pt + rule-color)
]

// Local-only Left-Aligned Candidate Header
#stack(
  spacing: 0.65em,
  text(size: (layout.font_pt + 10.6) * 1pt, weight: "bold", fill: accent)[#data.header.full_name],
  if data.header.contact_parts.len() > 0 [
    #text(size: (layout.font_pt - 0.5) * 1pt, fill: muted)[#data.header.contact_parts.join(" · ")]
  ],
)

#section("Summary")
#text(size: layout.font_pt * 1pt)[#data.content.summary]

#if data.content.skill_groups.len() > 0 [
  #section("Technical Skills")
  #for group in data.content.skill_groups [
    #block(spacing: 0.74em)[
      #text(weight: "bold")[#group.category:] #group.items.join(", ")
    ]
  ]
]

#if data.content.experience_sections.len() > 0 [
  #section("Experience")
  #for (idx, exp) in data.content.experience_sections.enumerate() [
    #let sub_parts = (exp.organization, exp.location).filter(x => x != none and x != "")
    #block(above: if idx == 0 { 0pt } else { layout.role_gap_em * 1em }, below: 0.25em)[
      #grid(
        columns: (1fr, auto),
        gutter: 8pt,
        [#text(weight: "bold")[#exp.role]],
        [#if exp.period != none and exp.period != "" [
          #text(size: (layout.font_pt - 0.4) * 1pt, fill: muted)[#exp.period]
        ]],
      )
      #if sub_parts.len() > 0 [
        #v(-0.35em)
        #text(size: (layout.font_pt - 0.5) * 1pt, style: "italic", fill: muted)[#sub_parts.join(", ")]
      ]
    ]
    #if exp.bullets.len() > 0 [
      #v(-0.15em)
      #for b in exp.bullets [
        - #b
      ]
    ]
  ]
]

#if data.content.education.len() > 0 [
  #section("Education")
  #for (idx, ed) in data.content.education.enumerate() [
    #let inst_parts = (ed.institution, ed.location).filter(x => x != none and x != "")
    #block(above: if idx == 0 { 0pt } else { 0.55em }, below: 0.2em)[
      #grid(
        columns: (1fr, auto),
        gutter: 8pt,
        [#text(weight: "bold")[#ed.degree]],
        [#if ed.period != none and ed.period != "" [
          #text(size: (layout.font_pt - 0.4) * 1pt, fill: muted)[#ed.period]
        ]],
      )
      #if inst_parts.len() > 0 [
        #v(-0.35em)
        #text(size: (layout.font_pt - 0.5) * 1pt, style: "italic", fill: muted)[#inst_parts.join(", ")]
      ]
      #if ed.note != none and ed.note != "" [
        #v(0.15em)
        #text(size: (layout.font_pt - 0.4) * 1pt, fill: muted)[#ed.note]
      ]
    ]
  ]
] else if data.content.education_lines.len() > 0 [
  #section("Education")
  #for ed in data.content.education_lines [
    #block(spacing: 0.5em)[#ed]
  ]
]

#if data.content.publications.len() > 0 [
  #section("Publications")
  #for pub in data.content.publications [
    #block(spacing: 0.55em)[#pub]
  ]
]
