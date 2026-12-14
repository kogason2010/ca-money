// The map and the adjacent county list use the same distinct-facility counts.
// Keep both statewide when a county is selected so the user can switch counties.
export function countyMap(covered, select) {
  const svg = document.getElementById("county-map");
  const status = document.getElementById("map-status");
  // Label small or densely clustered counties in the margins of the fixed viewBox.
  // Anchors are geographic centroids. Offsets only control text placement.
  const labels = {
    "San Francisco": [2, 196, "start", 53, 175],
    "Santa Clara": [2, 229, "start", 91, 212],
    "Santa Barbara": [114, 274, "end", 129, 274],
    "Los Angeles": [98, 301, "end", 168, 305],
    "Orange": [127, 329, "end", 181, 329],
    "San Diego": [192, 353, "end", 224, 349],
    "Yolo": [203, 85, "start", 169, 85],
    "Sacramento": [203, 114, "start", 176, 114],
    "Merced": [236, 148, "start", 206, 148],
    "Fresno": [260, 183, "start", 238, 183],
  };
  let paths, annotations, current = new Map(), selected = "";
  const name = d => d.properties.name;
  const count = d => current.get(name(d))?.facilities ?? 0;
  function description(d) {
    const n = count(d);
    const label = n ? n + (n === 1 ? " facility" : " facilities")
      : covered.has(name(d)) ? "No matches for these filters" : "No listing in sample";
    return name(d) + " · " + label;
  }
  function restore() {
    if (!selected) status.textContent = "Point to a county or select it to filter the tables.";
    else status.textContent = selected + (current.has(selected)
      ? " selected · Select again to clear" : " has no matches. Choose another county.");
  }
  function render() {
    if (!paths) return;
    paths.attr("data-level", d => Math.min(count(d), 5))
      .classed("no-match", d => covered.has(name(d)) && !count(d))
      .attr("aria-label", description)
      .attr("role", d => count(d) ? "button" : "img")
      .attr("aria-pressed", d => count(d) ? String(name(d) === selected) : null)
      .attr("tabindex", d => count(d) ? 0 : null);
    paths.select("title").text(description);
    annotations.attr("display", d => count(d) ? null : "none")
      .select("text").text(d => name(d) + "  " + count(d));
    restore();
  }
  async function load() {
    const response = await fetch("data/geo/ca-counties.topo.json");
    if (!response.ok) throw Error(response.status);
    const topo = await response.json();
    const counties = topojson.feature(topo, topo.objects.counties);
    const projection = d3.geoAlbers().parallels([34, 40.5]).rotate([120, 0])
      .fitExtent([[8, 7], [352, 358]], counties);
    const path = d3.geoPath(projection);
    paths = d3.select(svg).selectAll("path").data(counties.features).join("path")
      .attr("d", path).attr("data-county", name)
      .on("mouseenter focus", (_, d) => { status.textContent = description(d); })
      .on("mouseleave blur", restore)
      .on("click", (_, d) => { if (count(d)) select(name(d)); })
      .on("keydown", (event, d) => {
        if (count(d) && ["Enter", " "].includes(event.key)) {
          event.preventDefault();
          select(name(d));
        }
      });
    paths.append("title");
    annotations = d3.select(svg).append("g").attr("aria-hidden", "true").selectAll("g")
      .data(counties.features.filter(d => labels[name(d)])).join("g");
    annotations.append("polyline").attr("points", d => {
      const [x, y, anchor, bendX, bendY] = labels[name(d)];
      const end = anchor === "start" && x === 2 ? [bendX, y - 12] : [x + (anchor === "start" ? -4 : 4), y];
      return [path.centroid(d), [bendX, bendY], end].join(" ");
    });
    annotations.append("circle").attr("r", 2.5)
      .attr("cx", d => path.centroid(d)[0]).attr("cy", d => path.centroid(d)[1]);
    annotations.append("text").attr("x", d => labels[name(d)][0]).attr("y", d => labels[name(d)][1])
      .attr("text-anchor", d => labels[name(d)][2]).attr("dy", ".32em")
      .on("click", (_, d) => select(name(d)));
    render();
    svg.removeAttribute("hidden");
    document.getElementById("map-key").hidden = false;
  }
  load().catch(() => {
    paths = null;
    status.textContent = "County map unavailable. Use the county list or filters.";
  });
  return (counts, county) => {
    current = counts;
    selected = county;
    render();
  };
}
