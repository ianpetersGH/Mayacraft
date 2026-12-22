/**
 * Play link: "Play in Minecraft" opens Minecraft on the iPad and joins this server.
 *
 * playLink() returns an <a class="play"> to GET /api/server/join, which redirects to a
 * minecraft:// connect link for the server the page came from.
 */

/** The play link. Example: root.append(playLink()). */
export function playLink() {
  return Object.assign(document.createElement("a"), {
    className: "play", href: "/api/server/join", textContent: "▶️ Play in Minecraft",
  });
}
