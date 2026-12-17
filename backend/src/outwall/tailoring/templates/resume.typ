#let data = json("resume_data.json")
#let layout = data.layout

#let accent = rgb("#111827")
#let muted = rgb("#374151")
#let rule-color = rgb("#9ca3af")
#let subline-gap = layout.subline_gap_em * 1em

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
  indent: 0.55em,
  body-indent: 0.45em,
  spacing: layout.bullet_spacing_em * 1em,
)

#let section(title) = block(
  above: layout.section_above_em * 1em,
  below: layout.section_below_em * 1em,
  breakable: false,
  sticky: true,
)[
  #stack(
    dir: ttb,
    spacing: 0.36em,
    text(size: (layout.font_pt + 1.1) * 1pt, weight: "bold", fill: accent)[#title],
    line(length: 100%, stroke: 0.6pt + rule-color),
  )
]

// Local-only Left-Aligned Candidate Header
#block(above: 0em, below: layout.header_below_em * 1em, width: 100%)[
  #stack(
    dir: ttb,
    spacing: 0.65em,
    text(size: (layout.font_pt + 10.6) * 1pt, weight: "bold", fill: accent)[#data.header.full_name],
    if data.header.contact_parts.len() > 0 [
      #text(size: (layout.font_pt - 0.5) * 1pt, fill: muted)[#data.header.contact_parts.join(" · ")]
    ],
  )
]

#section("Summary")
#text(size: layout.font_pt * 1pt)[#data.content.summary]

#if data.content.skill_groups.len() > 0 [
  #section("Technical Skills")
  #for group in data.content.skill_groups [
    #block(above: layout.skill_gap_em * 1em, below: layout.skill_gap_em * 1em, breakable: false)[
      #text(weight: "bold")[#group.category:] #group.items.join(", ")
    ]
  ]
]

#if data.content.experience_sections.len() > 0 [
  #section("Experience")
  #for (idx, exp) in data.content.experience_sections.enumerate() [
    #let sub_parts = (exp.organization, exp.location).filter(x => x != none and x != "")
    #block(
      above: if idx == 0 { layout.role_first_above_em * 1em } else { layout.role_next_above_em * 1em },
      below: layout.role_below_em * 1em,
      breakable: false,
      sticky: true,
    )[
      #stack(
        dir: ttb,
        spacing: subline-gap,
        [#text(weight: "bold")[#exp.role] #h(1fr) #if exp.period != none and exp.period != "" [#text(size: (layout.font_pt - 0.4) * 1pt, fill: accent)[#exp.period]]],
        if sub_parts.len() > 0 [
          #text(size: (layout.font_pt - 0.5) * 1pt, style: "italic", fill: muted)[#sub_parts.join(", ")]
        ],
      )
    ]
    #if exp.bullets.len() > 0 [
      #list(..exp.bullets.map(b => [#b]))
    ]
  ]
]

#if data.content.education.len() > 0 [
  #section("Education")
  #for ed in data.content.education [
    #let inst_parts = (ed.institution, ed.location).filter(x => x != none and x != "")
    #block(
      above: layout.edu_above_em * 1em,
      below: layout.edu_below_em * 1em,
      breakable: false,
    )[
      #stack(
        dir: ttb,
        spacing: subline-gap,
        [#text(weight: "bold")[#ed.degree] #h(1fr) #if ed.period != none and ed.period != "" [#text(size: (layout.font_pt - 0.4) * 1pt, fill: accent)[#ed.period]]],
        if inst_parts.len() > 0 [
          #text(size: (layout.font_pt - 0.5) * 1pt, style: "italic", fill: muted)[#inst_parts.join(", ")]
        ],
      )
      #if ed.note != none and ed.note != "" [
        #block(above: 0.62em, below: 0em)[
          #text(size: (layout.font_pt - 0.4) * 1pt, fill: accent)[#ed.note]
        ]
      ]
    ]
  ]
] else if data.content.education_lines.len() > 0 [
  #section("Education")
  #for ed in data.content.education_lines [
    #block(above: 0.45em, below: 0.45em, breakable: false)[#ed]
  ]
]

#if data.content.publications.len() > 0 [
  #section("Publications")
  #for pub in data.content.publications [
    #block(above: 0.5em, below: 0.5em, breakable: false)[#pub]
  ]
]
