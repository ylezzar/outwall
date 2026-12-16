#let data = json("resume_data.json")
#let layout = data.layout

#set page(
  paper: "us-letter",
  margin: (x: layout.margin_x_in * 1in, y: layout.margin_y_in * 1in),
)

#set text(
  font: ("Helvetica Neue", "Liberation Sans", "DejaVu Sans", "New Computer Modern"),
  size: layout.font_pt * 1pt,
  fill: rgb("#111827"),
)

#set par(
  leading: layout.leading_em * 1em,
  spacing: layout.par_spacing_pt * 1pt,
  justify: false,
)

#let section_heading(title) = {
  v(layout.section_gap_pt * 1pt)
  text(
    size: (layout.font_pt + 0.5) * 1pt,
    weight: "bold",
    fill: rgb("#0f172a"),
    tracking: 0.4pt,
    upper(title),
  )
  v(-4pt)
  line(length: 100%, stroke: 0.6pt + rgb("#cbd5e1"))
  v(2pt)
}

// Local-only Candidate Header
#align(center)[
  #text(size: (layout.font_pt + 6.5) * 1pt, weight: "bold", fill: rgb("#0f172a"))[
    #data.header.full_name
  ]
  #if data.header.contact_parts.len() > 0 [
    #v(2pt)
    #text(size: (layout.font_pt - 1.0) * 1pt, fill: rgb("#475569"))[
      #data.header.contact_parts.join("  |  ")
    ]
  ]
  #v(2pt)
  #text(size: layout.font_pt * 1pt, weight: "semibold", fill: rgb("#334155"))[
    #data.content.headline
  ]
]

#v(3pt)
#text(size: layout.font_pt * 1pt)[#data.content.summary]

#if data.content.skill_groups.len() > 0 [
  #section_heading("Skills")
  #for group in data.content.skill_groups [
    #par(spacing: 2.5pt)[
      #text(weight: "bold")[#group.category:] #group.items.join(", ")
    ]
  ]
]

#if data.content.experience_sections.len() > 0 [
  #section_heading("Experience")
  #for exp in data.content.experience_sections [
    #grid(
      columns: (1fr, auto),
      gutter: 8pt,
      [
        #text(weight: "bold")[#exp.role]#if exp.organization != none and exp.organization != "" [ — #text(style: "italic")[#exp.organization]]
      ],
      [
        #if exp.period != none and exp.period != "" [
          #text(size: (layout.font_pt - 0.5) * 1pt, fill: rgb("#475569"))[#exp.period]
        ]
      ],
    )
    #if exp.bullets.len() > 0 [
      #v(1pt)
      #set list(tight: true, indent: 6pt, body-indent: 5pt, spacing: layout.bullet_spacing_pt * 1pt)
      #for b in exp.bullets [
        - #b
      ]
    ]
    #v(layout.role_gap_pt * 1pt)
  ]
]

#if data.content.education_lines.len() > 0 [
  #section_heading("Education")
  #for ed in data.content.education_lines [
    #par(spacing: 2pt)[#ed]
  ]
]
