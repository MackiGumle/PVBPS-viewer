#version 330
// Houses (files) and the road surface (folders: their gaps between the houses are the streets).
uniform float time;
uniform float base;  // district depth: folders down to this depth hold avenues and streets
uniform float m1;    // avenue half width (world units); each level narrows by `narrowing`
uniform float narrowing;

in vec2 v_uv;
in vec2 v_world;
in vec3 v_color;
in vec2 v_info;     // depth, is_dir
in float v_visits;

out vec4 fragColor;

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), u.x), u.y);
}

void main() {
    // Tile size in pixels, from screen-space derivatives of the 0..1 tile coordinates.
    vec2 px = 1.0 / max(fwidth(v_uv), vec2(1e-6));
    vec2 edge_px = min(v_uv, 1.0 - v_uv) * px;   // distance to the nearest edge, in pixels
    float edge = min(edge_px.x, edge_px.y);

    if (v_info.y > 0.5) {
        // Road: packed snow over dark asphalt, a hint of the district's colour. The pattern is
        // in world units, so it doesn't stretch with the folder; it fades out when it would
        // be finer than a pixel.
        float ppw = 1.0 / max(fwidth(v_world.x), 1e-6);   // pixels per world unit
        float n = noise(v_world * 1.7) * 0.6 + noise(v_world * 6.3) * 0.4;
        float detail = smoothstep(0.3, 1.5, ppw);
        float snow = mix(0.55, 0.35 + 0.45 * n, detail);
        vec3 asphalt = vec3(0.13, 0.14, 0.19) + v_color * 0.25;
        vec3 road = mix(asphalt, vec3(0.70, 0.75, 0.86), snow) * 0.85;
        // The gaps inside a folder are its children's roads: avenues and streets are snowy
        // and light, deeper alleys sink into the district's dark ground, so a big disk seen
        // from afar keeps its colours instead of turning grey.
        float lane = v_info.x - base;          // 0: avenues inside, 1: streets, 2+: alleys
        float light = lane < 0.5 ? 1.0 : (lane < 1.5 ? 0.75 : 0.0);
        float road_px = 2.0 * m1 * pow(narrowing, max(lane, 0.0)) * ppw;   // zoomed in: snowy too
        light = max(light, 0.75 * smoothstep(3.0, 8.0, road_px));
        vec3 ground = v_color * 0.9 + vec3(0.02, 0.025, 0.05);
        fragColor = vec4(mix(ground, road, light), 1.0);
        return;
    }

    // WizTree-style cushion: brighter in the middle, darker at the edges.
    vec2 c = 1.0 - 4.0 * (v_uv - 0.5) * (v_uv - 0.5);
    float cushion = 0.55 + 0.45 * sqrt(max(c.x * c.y, 0.0));
    vec3 col = v_color * cushion * 0.8;          // night: everything a bit darker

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
    fragColor = vec4(col, 1.0);
}
