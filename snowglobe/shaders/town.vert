#version 330
// One instance per tile. The camera matrices come from arcade's WindowBlock.
uniform WindowBlock {
    mat4 projection;
    mat4 view;
} window;

uniform float world;       // world units per layout unit

in vec2 in_pos;            // unit quad corner, 0..1
in vec4 in_rect;           // x, y, w, h in layout units [0,1]
in vec3 in_color;
in vec2 in_info;           // depth, is_dir
in float in_visits;

out vec2 v_uv;
out vec2 v_world;          // world position: road texture that doesn't stretch with the tile
out vec3 v_color;
out vec2 v_info;
out float v_visits;

void main() {
    vec2 p = (in_rect.xy + in_pos * in_rect.zw) * world;
    gl_Position = window.projection * window.view * vec4(p, 0.0, 1.0);
    v_uv = in_pos;
    v_world = p;
    v_color = in_color;
    v_info = in_info;
    v_visits = in_visits;
}
