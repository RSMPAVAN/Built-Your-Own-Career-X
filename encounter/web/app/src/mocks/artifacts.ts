// JSON artifact bodies for the mock /api/artifacts endpoint (script lines §7.3, factsheet, briefs, QA).

const scriptOptions: Record<string, unknown[]> = {
  A: [
    { id: "A-01", segment: "cold_open", speaker: "anchor", text: "Chicago, eleventh September 1893. Seven thousand people, and a monk nobody had heard of. He said five words before they stood up.", emotion: "hushed", audio_tags: ["[soft]"], camera: "A1", est_seconds: 9.5, fact_ids: ["f03", "f07"] },
    { id: "A-02", segment: "cold_open", speaker: "guest", text: "Sisters and brothers of America.", emotion: "calm", audio_tags: [], camera: "A4", est_seconds: 2.4, fact_ids: ["f07"] },
    { id: "A-03", segment: "intro", speaker: "anchor", text: "Welcome to The Encounter. Tonight, the man behind those words: Swami Vivekananda.", emotion: "warm", audio_tags: [], camera: "A3", est_seconds: 5.8, fact_ids: [] },
    { id: "A-04", segment: "slice_1", speaker: "anchor", text: "You were given a few minutes at the end of a long day. Were you nervous?", emotion: "curious", audio_tags: [], camera: "A2", est_seconds: 4.6, fact_ids: ["f08"] },
  ],
  B: [
    { id: "B-01", segment: "cold_open", speaker: "anchor", text: "December 1892. A rock off the tip of India, and three nights alone with the sea.", emotion: "hushed", audio_tags: [], camera: "broll", broll_ref: "kanyakumari_rock.jpg", est_seconds: 7.2, fact_ids: ["f11"] },
  ],
  C: [
    { id: "C-01", segment: "cold_open", speaker: "anchor", text: "Riya, nineteen, from Pune asks: if you came back today, what would you tell us first?", emotion: "light", audio_tags: [], camera: "A3", est_seconds: 6.1, fact_ids: [] },
  ],
};

export function artifactJson(episodeId: string, path: string): unknown {
  const opt = path.match(/option_([A-Z])\//)?.[1];
  if (path.endsWith("script.json")) {
    return { episode_id: episodeId, option: opt ?? null, wpm: 150, est_total_seconds: opt === "B" ? 588 : opt === "C" ? 605 : 612, lines: scriptOptions[opt ?? "A"] ?? scriptOptions.A };
  }
  if (path.endsWith("factsheet.json")) {
    return {
      episode_id: episodeId,
      facts: [
        { id: "f03", text: "The Parliament of the World's Religions opened in Chicago on 11 September 1893.", source: "https://en.wikipedia.org/wiki/Parliament_of_the_World%27s_Religions" },
        { id: "f07", text: "He began his address with 'Sisters and Brothers of America'.", source: "https://www.ramakrishnavivekananda.info/vivekananda/volume_1/addresses_at_the_parliament/v1_c1_response_to_welcome.htm" },
      ],
    };
  }
  if (path.endsWith("brief.json")) {
    return { guest_name: { value: "Dr. A. P. J. Abdul Kalam", source: "user", note: "" }, duration_min: { value: opt === "B" ? 5 : 10, source: opt === "B" ? "auto" : "user", note: "" } };
  }
  if (path.endsWith("slices.json")) {
    return { candidates: 10, picked: [{ id: "s1", title: "Chicago 1893", score: 24 }, { id: "s2", title: "Kanyakumari rock", score: 22 }, { id: "s3", title: "Belur Math", score: 19 }] };
  }
  if (path.endsWith("shots.json")) {
    return { shots: 96, median_seconds: 5.8, broll_pct: 17, sample: [{ id: "A3-007", start: 41.2, end: 47.9, type: "talking", angle: "A3", speaker: "guest", transition: "j_cut", status: "generated" }] };
  }
  if (path.endsWith(".md")) {
    return "# Notes\n\nNo notes yet.";
  }
  return { path, note: "Mock artifact" };
}
