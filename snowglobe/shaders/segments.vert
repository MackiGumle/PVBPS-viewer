#version 330
// One instance per line segment, expanded to a quad. Road markings and tyre tracks.
uniform WindowBlock {
    mat4 projection;
    mat4 view;
} window;

uniform float zoom;        // pixels per world unit
uniform vec2 px_range;     // on-screen width limits, pixels

in vec2 in_pos;            // unit quad corner: x along the segment 0..1, y across 0..1
in vec4 in_seg;            // x0, y0, x1, y1 (world)
in vec4 in_color;
in vec2 in_style;          // width (world), dash period (world; 0 = solid)

out vec4 v_color;
out float v_along;         // world units from the segment start
out float v_dash;
out float v_width_px;      // the width before clamping, for fading out

void main() {
    vec2 a = in_seg.xy, b = in_seg.zw;
    vec2 d = b - a;
    float len = length(d);
    vec2 dir = len > 0.0 ? d / len : vec2(1.0, 0.0);
    vec2 nrm = vec2(-dir.y, dir.x);
    float w = clamp(in_style.x * zoom, px_range.x, px_range.y) / zoom;
    vec2 p = a + d * in_pos.x + nrm * (in_pos.y - 0.5) * w;
    gl_Position = window.projection * window.view * vec4(p, 0.0, 1.0);
    v_color = in_color;
    v_along = len * in_pos.x;
    v_dash = in_style.y;
    v_width_px = in_style.x * zoom;
}
