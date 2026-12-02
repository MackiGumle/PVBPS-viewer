#version 330
uniform float alpha;       // overall opacity
uniform float fade_px;     // segments thinner than this on screen fade out

in vec4 v_color;
in float v_along;
in float v_dash;
in float v_width_px;

out vec4 fragColor;

void main() {
    if (v_dash > 0.0 && fract(v_along / v_dash) > 0.55) discard;
    float a = v_color.a * alpha * smoothstep(fade_px * 0.5, fade_px, v_width_px);
    if (a <= 0.003) discard;
    fragColor = vec4(v_color.rgb, a);
}
