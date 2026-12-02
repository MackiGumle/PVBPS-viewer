#version 330
// mode 0: houses and district ground. mode 1: district outlines only (drawn on top).
uniform int mode;
uniform float time;

in vec2 v_uv;
in vec3 v_color;
in vec2 v_info;     // depth, is_dir
in float v_visits;

out vec4 fragColor;

void main() {
    // Tile size in pixels, from screen-space derivatives of the 0..1 tile coordinates.
    vec2 px = 1.0 / max(fwidth(v_uv), vec2(1e-6));
    vec2 edge_px = min(v_uv, 1.0 - v_uv) * px;   // distance to the nearest edge, in pixels
    float edge = min(edge_px.x, edge_px.y);

    if (mode == 1) {
        // District outline: thicker for shallower directories.
        float width = max(3.0 - v_info.x, 1.0);
        if (edge > width) discard;
        fragColor = vec4(0.02, 0.03, 0.08, 0.85);
        return;
    }

    bool is_dir = v_info.y > 0.5;
    // WizTree-style cushion: brighter in the middle, darker at the edges.
    vec2 c = 1.0 - 4.0 * (v_uv - 0.5) * (v_uv - 0.5);
    float cushion = 0.55 + 0.45 * sqrt(max(c.x * c.y, 0.0));
    vec3 col = v_color * cushion * 0.8;          // night: everything a bit darker

    if (!is_dir) {
        // Snow on the roof: the top 14 % of a house, only once the house is tall enough on
        // screen to show it (tiny houses would turn into white stripes).
        float cap = 0.14;
        float show_cap = smoothstep(10.0, 22.0, px.y);
        float snow = smoothstep(1.0 - cap, 1.0 - cap + 0.04, v_uv.y) * show_cap;
        col = mix(col, vec3(0.92, 0.95, 1.0), snow * 0.85);

        // Lit windows: warm light from the first visit on, warmer with more visits. Big houses
        // get a window grid, small ones just glow.
        float glow = v_visits > 0.0 ? clamp(0.45 + log(1.0 + v_visits) / 6.0, 0.0, 1.0) : 0.0;
        if (glow > 0.0) {
            vec3 warm = vec3(1.0, 0.78, 0.35);
            float flicker = 0.9 + 0.1 * sin(time * 3.0 + v_uv.x * 7.0);
            if (px.x > 24.0 && px.y > 24.0) {
                vec2 cell = fract(v_uv * vec2(4.0, 3.0 / (1.0 - cap)));
                float win = step(0.3, cell.x) * step(cell.x, 0.7) * step(0.3, cell.y) * step(cell.y, 0.75)
                          * step(v_uv.y, 1.0 - cap);
                col = mix(col, warm * flicker, win * glow);
                col += warm * glow * 0.12;
            } else {
                col = mix(col, warm * flicker, glow * 0.75);
            }
        }
        // Thin dark outline so neighbouring houses stay distinguishable.
        col *= mix(0.55, 1.0, smoothstep(0.0, 1.0, edge));
    }
    fragColor = vec4(col, 1.0);
}
