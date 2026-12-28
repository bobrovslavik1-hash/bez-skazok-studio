// hop.c — «Перелёт»: заставка выпуска и переход между темами. Рисует по заданию (job.txt): какие темы, где они на планете, какие заголовки.
// ./hop кадр0 кадр1 > кадры rgba с прозрачностью — ложатся поверх записи. Папка задания — JOB, планета (geo.py) — GEO.
#include "core.h"
enum { NP = 150000 };
typedef struct { V3 p; int cid, label; float D, sz; } Topic;                                    // label −1 — места нет: видна вся планета
typedef struct { int type, a, b, num, nl, ln[4]; float t0; } Shot;                             // type: 0 — заставка, 1 — перелёт, 2 — итог (вся планета)
static float rgl[H * W];
static Topic TP[64]; static int ntp; static Shot SH[64]; static int nsh, mLogo[2], mSub, nlogo; static float total;

// ---------- перелёт ----------
static Shot *CS; static float CT;                                                              // текущая сцена и её время
#define T_FLY0 .10f
#define T_FLY1 1.42f
#define T_OPEN 2.30f
#define T_OPEN1 2.70f
static float HOLD = 0;                                                                         // длинный заголовок стоит дольше: успеть прочитать (28.12)
#define T_OUT (4.05f + HOLD)
static float flys(float t) { return s5(lin(T_FLY0, T_FLY1, t)); }
static void cam_hop(float t, Cam *k) {
    Topic *a = TP + CS->a, *b = TP + CS->b; float s = flys(t), om = ang(a->p, b->p), sg = (a->p.x * b->p.y - a->p.y * b->p.x) > 0 ? 1 : -1, bump = fmaxf(0, sinf(PI * s)), pk = logf(.30f + 1.25f * om) - .5f * (logf(a->D) + logf(b->D)); if (pk < .28f) pk = .28f; if (om < .02f) pk = 1.05f;
    float D = expf(mx(logf(a->D), logf(b->D), s) + pk * powf(bump, 1.15f)) * (1 - .055f * lin(T_FLY1 - .2f, 3.f, t)) * (1 + .06f * (1 - lin(0, .5f, t))), tilt = mx(.66f, .24f, bump), hd = sg * mx(mx(.20f, -.16f, s), .34f, bump * .8f), px = W * (H > W ? .5f : mx(.735f, .5f, bump)), py = H * (H > W ? .40f : mx(.47f, .50f, bump));
    frame3(nrm(slerp(a->p, b->p, s)), D, tilt, hd, -sg * .13f * bump, px, py, mx(5.f, 1.5f, bump), k);
}
static void cam_far(float t, Cam *k) {                                                         // итог: от последней темы — на всю планету
    Topic *a = TP + CS->a; float s = s5(lin(.10f, 1.5f, t)); V3 far = geo(27, 40); float D = expf(mx(logf(a->D), logf(H > W ? 2.9f : 3.25f), s)); frame3(nrm(slerp(a->p, far, s)), D, .66f * (1 - s), .18f * (1 - s) - .10f * lin(1.2f, 3.f, t), 0, W * (H > W ? .5f : mx(.735f, .70f, s)), H * (H > W ? .40f : .5f), 4 * (1 - s), k);
}
static void cam_intro(float t, Cam *k) {
    float s = eo(lin(.05f, 1.75f, t), 3.4f), e = s5(lin(1.80f, 3.0f, t)), D = mx(mx(H > W ? 4.2f : 5.2f, H > W ? 2.95f : 3.05f, s), H > W ? 1.25f : .92f, e) - .02f * lin(3, 4.1f, t); frame3(geo(mx(-128, 33, s) + 2.5f * t, mx(6, 41, s)), D, 0, 0, .10f * (1 - s) - .04f * (1 - e), W / 2.f, H * mx(H > W ? .44f : .5f, H > W ? 1.02f : 1.70f, e), 0, k);
}
// ---------- кольцо: тема закрывается в точку на карте и открывается из неё ----------
static void iris(float x, float y, float r, float soft, float g, int inside_planet) {           // внутри круга — ведущий (al = 0), снаружи — сцена
    if (r <= 0) return; float ws = 5 + soft * 26;
    for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float d = hypotf(i + .5f - x, j + .5f - y), m = cl((d - r) / 3 + .5f); int o = j * W + i; al[o] = fminf(al[o], fmaxf(m, inside_planet ? soft : 0)); float e = (d - r) / ws, q = g * (expf(-e * e) + .22f * expf(-fabsf(d - r) / (ws * 4.5f))); rgl[o] += q; }
}
static void title(const Shot *s, float t) {
    float in = 1.12f, x0 = H > W ? 64 : 112; int n = s->nl; if (t < in) return; float lh = 0; for (int i = 0; i < n; i++) lh = fmaxf(lh, MK[s->ln[i]].base + 24.f);
    float z = mx(1, H > W ? .62f : .47f, s5(lin(T_OPEN - .04f, T_OPEN1 + .12f, t))), yb = H > W ? H - 540 : mx(H - 142, H - 196, 1 - (z - .47f) / .53f), y1 = yb - (n - 1) * lh * z, top = y1 - MK[s->ln[0]].base * z, out = ei(lin(T_OUT - .30f, T_OUT, t), 2.6f), sh = ss(in, in + .35f, t) * (1 - ss(T_OUT - .30f, T_OUT, t)), wd = 0; for (int i = 0; i < n; i++) wd = fmaxf(wd, MK[s->ln[i]].w * z);
    for (int j = 0; j < H; j++) { float v = ss(top - 230 * z, top + 50 * z, j) * .82f * sh * (1 - ss(yb + 12, yb + 64, j) * cl((1 - z) / .38f)); if (v <= 0) continue; for (int i = 0; i < W; i++) { float a = v * (1 - ss(x0 + wd * .72f, x0 + wd * 1.35f + 60, i)); if (a <= 0) continue; int o = j * W + i; float k = 1 - a; dsp[o * 3] = dsp[o * 3] * k + 8 * a; dsp[o * 3 + 1] = dsp[o * 3 + 1] * k + 9 * a; dsp[o * 3 + 2] = dsp[o * 3 + 2] * k + 13 * a; al[o] = 1 - (1 - al[o]) * k; } }
    float ba = eo(lin(in, in + .32f, t), 4), bx = x0 - 34, by0 = top - 2, by1 = yb + 4, bh = (by1 - by0) * ba; if (out < 1) for (int j = (int)by0; j < by0 + bh * (1 - out); j++) for (int i = 0; i < (z > .7f ? 9 : 7); i++) if (j >= 0 && j < H) { float *q = lay + (j * W + (int)bx + i) * 4; q[0] = RED.r; q[1] = RED.g; q[2] = RED.b; q[3] = 1; if (j < ly0) ly0 = j; if (j >= ly1) ly1 = j + 1; }
    float ne = eo(lin(in + .02f, in + .30f, t), 4), zn = mx(1, z, .55f); if (s->num >= 0) put(s->num, x0, top - 32 * zn + (1 - ne) * 26, zn, (C3){.80f, .81f, .80f}, ne * (1 - out), ALL);
    for (int i = 0; i < n; i++) { float y = y1 + i * lh * z, h0 = (MK[s->ln[i]].h + 20) * z; for (int q = 0; q < 4; q++) { float tt = t + q * SHUT / 4, e = eo(lin(in + .05f + i * .07f, in + .42f + i * .07f, tt), 4.2f), o = ei(lin(T_OUT - .34f + i * .03f, T_OUT - .04f + i * .03f, tt), 2.6f); put(s->ln[i], x0, y + (1 - e) * h0 - o * h0, z, WHITE, .25f, y - MK[s->ln[i]].base * z - 6, y + (MK[s->ln[i]].h - MK[s->ln[i]].base) * z + 6); } }
}
static void hopshot(const Shot *s, float t) {
    Topic *a = TP + s->a, *b = TP + s->b; int fin = s->type == 2; void (*cam)(float, Cam *) = fin ? cam_far : cam_hop; Cam k; cam(t + SHUT / 2, &k); CS = (Shot *)s; float alA = 1 - ss(.35f, .9f, t); Hi hi[2] = {{a->cid, a->p, 3, alA}, {b->cid, b->p, fin ? 0 : 2.6f * (a->sz > 9 ? 1 : 1) * b->sz * eo(lin(1.05f, 1.75f, t), 2.0f), 1}};
    if (a->cid == b->cid && !fin) { hi[0].a = 0; hi[1].R = 3; hi[1].a = mx(1, .55f, sinf(PI * lin(.2f, 1.2f, t))); } SUN = sunat(nrm(sub(k.c, mul(k.f, -k.focus))));
    world(cam, t, 1, hi, fin ? 1 : 2); float x, y, z; int N = t < 1.6f ? 6 : 3;
    for (int q = 0; q < N; q++) { float tt = t + (q + .5f) * SHUT / N, w = 1.f / N; cam(tt, &k);
        if (!fin) { float hu = s5(lin(T_FLY0 - .02f, T_FLY1 - .10f, tt)), om = ang(a->p, b->p), ht = .012f + .13f * om * (om > 1 ? .8f : 1); int way = a->label >= 0 && b->label >= 0 && om > .004f; if (way) arc(&k, a->p, b->p, hu, ht, 1, 2.0f, w); V3 hp = way ? mul(slerp(a->p, b->p, hu), 1.0006f + ht * powf(fmaxf(1e-6f, sinf(PI * hu)), .9f)) : mul(b->p, 1.0006f); if (b->label >= 0 && (way || tt > T_FLY1 - .12f) && prj(&k, hp, &x, &y, &z) && !hid(&k, hp)) { float p = 1 + 2.4f * hit(tt, T_FLY1 - .10f, 5); spl(x, y, 5.5f, 0, 9 * w * p, (C3){1, .74f, .62f}); glow(x, y, 74 + 60 * (p - 1) / 2.4f, .85f * w, (C3){1, .15f, .10f}); }
            for (int r = 0; r < 2; r++) { float g = eo((tt - (T_FLY1 - .10f) - r * .42f) / .85f, 2.4f); if (b->label >= 0 && g > 0 && g < 1) ring3(&k, b->p, b->D * (.02f + .10f * g), 1.4f, 3.2f * (1 - g) * w, (C3){1, .28f, .2f}); } }
        else for (int i = 0; i < ntp; i++) { if (TP[i].label < 0) continue; float ti = .75f + i * .075f, u = tt - ti; if (u > 0 && dot(TP[i].p, k.c) > 1.01f && prj(&k, TP[i].p, &x, &y, &z)) { spl(x, y, 5.0f, 0, (4 + 14 * expf(-u * 7)) * w, (C3){1, .55f, .42f}); glow(x, y, 46 + 90 * expf(-u * 5), .8f * w, (C3){1, .16f, .10f}); float g = eo(u / .8f, 2.5f); if (g < 1) ring3(&k, TP[i].p, .02f + .10f * g, 1.0f, 2.4f * (1 - g) * w, (C3){1, .3f, .22f}); } int o = i - 1; while (o >= 0 && TP[o].label < 0) o--; if (o >= 0 && u > 0 && ang(TP[o].p, TP[i].p) > .004f) arc(&k, TP[o].p, TP[i].p, eo(u / .5f, 2), .03f + .14f * ang(TP[o].p, TP[i].p), .55f, 1.1f, w); } }
    cam(t + SHUT / 2, &k);
    post((int)(t * FPS) + s->a * 777); for (int i = 0; i < W * H; i++) al[i] = 1; memset(rgl, 0, sizeof rgl);
    if (!fin && t > 1.25f && b->label >= 0) { float ap = eo(lin(1.25f, 1.6f, t), 3), x2, y2, z2, xq, yq, zq; const Mask *m = &MK[b->label]; if (prj(&k, b->p, &x2, &y2, &z2) && prj(&k, slerp(a->p, b->p, .90f), &xq, &yq, &zq)) { int left = xq > x2 + .5f; if (!left && x2 + 44 + m->w > W - 40) left = 1; if (left && x2 - 44 - m->w < 40) left = 0; { float lx = left ? x2 - 44 - m->w : x2 + 44, cxl = lx + m->w / 2.f, cyl = y2 + 2, rx = m->w / 2.f + 46, ry = 58; for (int j = (int)fmaxf(0, cyl - ry); j < fminf(H, cyl + ry); j++) for (int i = (int)fmaxf(0, cxl - rx); i < fminf(W, cxl + rx); i++) { float dx = fmaxf(0, fabsf(i - cxl) - m->w / 2.f + 14) / 60, dy = (j - cyl) / ry, q = 1 - dx * dx - dy * dy; if (q <= 0) continue; float k = 1 - .72f * ap * q * q * (3 - 2 * q) * .9f; float *p = dsp + (j * W + i) * 3; p[0] *= k; p[1] *= k; p[2] *= k; } } put(b->label, left ? x2 - 44 - m->w - (1 - ap) * 20 : x2 + 44 + (1 - ap) * 20, y2 + (yq > y2 + 30 ? -8 : m->base / 2.f + 12), 1, WHITE, ap, ALL); flushl(); } }
    float far = hypotf(W, H) * 1.02f;
    if (t < .36f) { Cam q; cam(t, &q); prj(&q, a->p, &x, &y, &z); float u = ei(lin(0, .36f, t), 1.7f); iris(x, y, far * (1 - u), 1 - u, 1.0f * ss(0, .12f, t) * (1 - ss(.30f, .36f, t) * .4f), 0); }
    if (t > T_OPEN) { cam(t, &k); float u = ei(lin(T_OPEN, T_OPEN1, t), 1.9f); if (fin) { x = k.cx; y = k.cy; } else prj(&k, b->p, &x, &y, &z); float r0 = fin ? 0 : 10; iris(x, y, r0 + far * u, u, 1 - ss(.75f, 1, u), 0); }
    for (int i = 0; i < W * H; i++) { float m = al[i]; dsp[i * 3] *= m; dsp[i * 3 + 1] *= m; dsp[i * 3 + 2] *= m; if (rgl[i] > .003f) { float g = rgl[i] * 2.5f; dsp[i * 3] += 255 * (1 - expf(-1.9f * g)); dsp[i * 3 + 1] += 255 * (1 - expf(-1.9f * g * .22f)); dsp[i * 3 + 2] += 255 * (1 - expf(-1.9f * g * .15f)); } }
    if (t >= T_OPEN1) for (int i = 0; i < W * H; i++) { al[i] = 0; dsp[i * 3] = dsp[i * 3 + 1] = dsp[i * 3 + 2] = 0; }
    title(s, t); flushl();
}

// ---------- заставка: огни планеты поднимаются и становятся названием ----------
typedef struct { V3 p, q, v, T; float d, sz; C3 c; } Part;
static Part *PA; static V3 *FL; static float simt;
enum { G = 32 };
#define S0 45.4545f
#define T_LIFT 1.86f
#define TS 2.15f
#define T_IOPEN 3.62f
#define T_IOPEN1 4.05f
static inline V3 field(V3 p) { p = add(p, v3(640, 640, 640)); int i = (int)p.x, j = (int)p.y, k = (int)p.z; float a = p.x - i, b = p.y - j, c = p.z - k; V3 o = {0, 0, 0}; for (int m = 0; m < 8; m++) { float w = (m & 1 ? a : 1 - a) * (m & 2 ? b : 1 - b) * (m & 4 ? c : 1 - c); o = add(o, mul(FL[(((k + (m >> 2)) & (G - 1)) * G + ((j + ((m >> 1) & 1)) & (G - 1))) * G + ((i + (m & 1)) & (G - 1))], w)); } return o; }
static int cmpx(const void *a, const void *b) { float x = *(const float *)a, y = *(const float *)b; return (x > y) - (x < y); }
static float LX[2], LY[2];
static void pinit(void) {
    sd = 99991; PA = calloc(NP, sizeof(Part)); FL = calloc(G * G * G, sizeof(V3)); V3 *A = calloc(G * G * G, sizeof(V3)), *B = calloc(G * G * G, sizeof(V3)); for (int i = 0; i < G * G * G; i++) A[i] = v3(gau(), gau(), gau());
#define AT(M, x, y, z) M[((((z) + G) & (G - 1)) * G + (((y) + G) & (G - 1))) * G + (((x) + G) & (G - 1))]
    for (int r = 0; r < 3; r++) { for (int z = 0; z < G; z++) for (int y = 0; y < G; y++) for (int x = 0; x < G; x++) { V3 s = {0, 0, 0}; for (int d = -1; d < 2; d += 2) { s = add(s, AT(A, x + d, y, z)); s = add(s, AT(A, x, y + d, z)); s = add(s, AT(A, x, y, z + d)); } AT(B, x, y, z) = add(mul(AT(A, x, y, z), .25f), mul(s, .125f)); } V3 *q = A; A = B; B = q; }
    float mm = 0; for (int z = 0; z < G; z++) for (int y = 0; y < G; y++) for (int x = 0; x < G; x++) { V3 dx = sub(AT(A, x + 1, y, z), AT(A, x - 1, y, z)), dy = sub(AT(A, x, y + 1, z), AT(A, x, y - 1, z)), dz = sub(AT(A, x, y, z + 1), AT(A, x, y, z - 1)); V3 c = v3(dy.z - dz.y, dz.x - dx.z, dx.y - dy.x); AT(FL, x, y, z) = c; mm += dot(c, c); } mm = 1 / sqrtf(mm / (G * G * G)); for (int i = 0; i < G * G * G; i++) FL[i] = mul(FL[i], mm);
    float (*ka)[2] = malloc(NP * 8), (*kb)[4] = malloc(NP * 16); V3 *P0 = malloc(NP * sizeof(V3)); C3 *C0 = malloc(NP * sizeof(C3)); Cam k; cam_intro(T_LIFT, &k); float R = k.F / sqrtf(dot(k.c, k.c) - 1);
    for (int i = 0; i < NP;) { int li = rnd() < .62f; Cloud *q = li ? &Cl : &Cc; float *p = q->p[(int)(rnd() * q->n)]; V3 v = v3(p[0], p[1], p[2]); float x, y, z; if (dot(v, k.c) < 1.02f || !prj(&k, v, &x, &y, &z) || (li && p[3] < rnd() * .5f)) continue; P0[i] = v3((x - k.cx) / S0 + gau() * .03f, (k.cy - y) / S0 + gau() * .03f, (dot(k.c, k.c) > 0 ? (dot(v, nrm(k.c)) - .5f) * R / S0 * .5f : 0)); C0[i] = li ? (C3){1, .62f, .26f} : (C3){.42f, .60f, .75f}; ka[i][0] = P0[i].x + gau() * 2.6f; ka[i][1] = i; i++; }
    float ar[2] = {(float)MK[mLogo[0]].w * MK[mLogo[0]].h, nlogo > 1 ? (float)MK[mLogo[1]].w * MK[mLogo[1]].h : 0};
    for (int i = 0; i < NP;) { int l = rnd() * (ar[0] + ar[1]) < ar[0] ? 0 : 1; const Mask *m = &MK[mLogo[l]]; float u = rnd() * m->w, v = rnd() * m->h; if (smp(m, 0, u, v) < .35f + .5f * rnd()) continue; kb[i][0] = kb[i][1] = LX[l] + u; kb[i][2] = LY[l] - m->base + v; kb[i][3] = 0; i++; }
    qsort(ka, NP, 8, cmpx); qsort(kb, NP, 16, cmpx);
    for (int i = 0; i < NP; i++) { int s = (int)ka[i][1]; Part *p = PA + i; p->p = p->q = P0[s]; p->c = C0[s]; p->T = v3((kb[i][1] - k.cx) / S0, (k.cy - kb[i][2]) / S0, 0); p->d = .30f * (kb[i][1] / W) + .16f * rnd(); p->sz = .7f + .6f * rnd(); V3 d = nrm(v3(P0[s].x, P0[s].y, 3)); float sp = 3 + 12 * rnd() * rnd(); p->v = v3(d.x * sp - P0[s].y * 1.1f, d.y * sp + P0[s].x * 1.1f, 2 + 5 * rnd()); }
    free(ka); free(kb); free(P0); free(C0); free(A); free(B); simt = 0;
}
static void psim(float u) {
    if (!PA) pinit(); const float dt = 1.f / 90;
    while (simt < u - 1e-4f) { float s = simt; for (int i = 0; i < NP; i++) { Part *p = PA + i; float g = ss(.30f + p->d, 1.05f + p->d, s), k = 125 * g, c = 2.6f + 20 * g, h = (1 - g) * ss(0, .3f, s); V3 f = add(field(v3(p->p.x * .13f, p->p.y * .13f - s * .5f, p->p.z * .13f + 9)), mul(field(v3(p->p.x * .42f + 5, p->p.y * .42f - s * 1.1f, p->p.z * .42f)), .62f)); f = mul(f, 86 * (1 - g) * ss(0, .16f, s)); f.z *= .4f; f.x += (-p->p.y * 10 - p->p.x * 7) * h; f.y += (p->p.x * 10 - p->p.y * 9) * h; f.z -= p->p.z * 6 * h; V3 a = add(add(mul(sub(p->T, p->p), k), mul(p->v, -c)), f); p->v = add(p->v, mul(a, dt)); p->p = add(p->p, mul(p->v, dt)); } simt += dt; }
}
static void intro(const Shot *s, float t) {
    CS = (Shot *)s; Cam k; cam_intro(t + SHUT / 2, &k); SUN = sunat(nrm(k.c)); float fade = 1 - .60f * ss(T_LIFT, T_LIFT + .6f, t) + .22f * ss(T_LIFT + .6f, T_LIFT + 1.3f, t), pf = 1 - ss(T_LIFT, T_LIFT + .45f, t), u = (t - T_LIFT) * TS; float x, y, z;
    if (fade > 0) { world(cam_intro, t, fade, 0, 0); for (int q = 0; q < 4; q++) { float tt = t + (q + .5f) * SHUT / 4, w = .25f * pf; if (pf <= 0) break; cam_intro(tt, &k); float st = fminf(.17f, 1.15f / (ntp > 1 ? ntp - 1 : 1)); for (int i = 0; i < ntp; i++) { float ti = .52f + i * st, v = tt - ti; if (v < 0 || TP[i].label < 0) continue; int o = i - 1; while (o >= 0 && TP[o].label < 0) o--; if (o >= 0 && ang(TP[o].p, TP[i].p) > .004f) arc(&k, TP[o].p, TP[i].p, eo(v / .30f, 1.6f), .03f + .15f * ang(TP[o].p, TP[i].p), 1, 1.35f, w); V3 p = TP[i].p; if (dot(p, k.c) > 1.01f && prj(&k, p, &x, &y, &z)) { spl(x, y, 5.2f, 0, (4 + 16 * expf(-v * 8)) * w, (C3){1, .60f, .46f}); glow(x, y, 44 + 110 * expf(-v * 6), .9f * w, (C3){1, .16f, .10f}); float g = eo(v / .7f, 2.5f); if (g < 1) ring3(&k, p, .02f + .11f * g, 1.1f, 2.6f * (1 - g) * w, (C3){1, .3f, .22f}); } } } }
    else for (int i = 0; i < W * H * 3; i += 3) acc[i] = .0036f, acc[i + 1] = .0043f, acc[i + 2] = .0062f;
    if (t > T_LIFT) { float gx = W / 2.f, gy = H * (H > W ? .44f : .5f), gg = ss(T_LIFT, T_LIFT + .6f, t); for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float dx = (i - gx) / W, dy = (j - gy) / W, g = expf(-(dx * dx * 5 + dy * dy * 9)) * gg; float *p = acc + (j * W + i) * 3; p[0] += .0075f * g; p[1] += .0085f * g; p[2] += .0125f * g; }
        psim(u); for (int i = 0; i < NP; i++) PA[i].q = PA[i].p; psim(u + SHUT * TS); int N = u < 1.8f ? 5 : 2; float w = 1.f / N, pa = 1 - ss(1.92f, 2.3f, u), px = W / 2.f, py = H * (H > W ? .44f : .5f);
        if (pa > 0) for (int q = 0; q < N; q++) { float f = (q + .5f) / N; for (int i = 0; i < NP; i++) { Part *p = PA + i; V3 v = add(mul(p->q, 1 - f), mul(p->p, f)); float zz = 33 - v.z; if (zz < 6) continue; float sc = 1500 / zz, g = ss(.6f + p->d, 1.3f + p->d, u), sp = sqrtf(dot(p->v, p->v)), co = 34 * fabsf(1 - 33 / zz), L = (.20f + .014f * fminf(sp, 30) + .12f * g) * w * pa * (mx(.7f, 1, ss(0, .28f, u)) + .9f * expf(-u * 9)); C3 c = cx(cx(p->c, (C3){1, .44f, .16f}, cl(sp * .02f) * (1 - g)), (C3){1.05f, .99f, .92f}, g); if (co > 26) co = 26; if (co > 3.5f) { if ((i + q) % 4) continue; L *= 4; } spl(px + v.x * sc, py - v.y * sc, .80f * p->sz * 33 / zz, co, L * 1.25f, c); } } }
    float f2 = 1 + .8f * hit(t, T_LIFT, 12); if (f2 > 1.01f) for (int i = 0; i < W * H * 3; i++) acc[i] *= f2;
    post((int)(t * FPS)); for (int i = 0; i < W * H; i++) al[i] = 1; memset(rgl, 0, sizeof rgl);
    float so = ss(1.78f, 2.02f, u); if (so > 0) { for (int l = 0; l < nlogo; l++) put(mLogo[l], LX[l], LY[l], 1, WHITE, so, ALL); float xs = mx(-300, W + 400, lin(1.95f, 2.95f, u)); for (int j = ly0; j < ly1; j++) for (int i = 0; i < W; i++) { float *q = lay + (j * W + i) * 4; if (q[3] <= 0) continue; float d = (i - xs + (j - H / 2) * .35f) / 70, g = expf(-d * d); q[0] = mx(q[0], q[3] * 1.05f, g); q[1] = mx(q[1], q[3] * 1.05f, g); q[2] = mx(q[2], q[3] * 1.02f, g); } flushl(); }
    static const C3 BC[3] = {{.239f, .745f, .431f}, {.949f, .663f, .231f}, {.604f, .627f, .659f}}; float by = LY[nlogo - 1] + 46, bx = nlogo > 1 ? LX[0] + 4 : W / 2.f - 189;       // три полосы канала: по одной на слог и на ноту
    for (int i = 0; i < 3; i++) { float a = eo(lin(2.74f + i * .13f, 2.96f + i * .13f, t), 3); if (a > 0) for (int j = (int)by; j < by + 15; j++) for (int q = 0; q < 112 * a; q++) { float ex = fmaxf(0, fmaxf(7.5f - q - .5f, q + .5f - (112 * a - 7.5f))), ey = j + .5f - by - 7.5f, v = cl(8 - sqrtf(ex * ex + ey * ey)); float *o = lay + (j * W + (int)bx + i * 133 + q) * 4; o[0] = BC[i].r * v; o[1] = BC[i].g * v; o[2] = BC[i].b * v; o[3] = v; if (j < ly0) ly0 = j; if (j >= ly1) ly1 = j + 1; } }
    float a2 = eo(lin(2.98f, 3.34f, t), 4); if (mSub >= 0) put(mSub, nlogo > 1 ? LX[0] + 4 : (W - MK[mSub].w) / 2.f, by + 88 + (1 - a2) * 22, 1, (C3){.82f, .82f, .81f}, a2, ALL); flushl();
    float far = hypotf(W, H) * .52f; if (t < .46f) { cam_intro(t, &k); float R = k.F / sqrtf(dot(k.c, k.c) - 1), v = eo(lin(0, .42f, t), 2.4f); float mm = ss(.16f, .44f, t); for (int i = 0; i < W * H; i++) al[i] = 1; float r = mx(far * 1.05f, R + 4, v); for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float d = hypotf(i + .5f - k.cx, j + .5f - k.cy), m = cl((d - r) / 3 + .5f); int o = j * W + i; al[o] = fmaxf(m, mm); float e = (d - r) / (5 + 26 * (1 - v)); rgl[o] += (expf(-e * e) + .2f * expf(-fabsf(d - r) / 60)) * ss(0, .1f, t) * (1 - ss(.30f, .46f, t)); } }
    if (t > T_IOPEN) { float v = ei(lin(T_IOPEN, T_IOPEN1, t), 1.9f); iris(W / 2.f, H * (H > W ? .44f : .5f), far * 1.05f * v, v, 1 - ss(.75f, 1, v), 0); }
    for (int i = 0; i < W * H; i++) { float m = al[i]; dsp[i * 3] *= m; dsp[i * 3 + 1] *= m; dsp[i * 3 + 2] *= m; if (rgl[i] > .003f) { float g = rgl[i] * 2.5f; dsp[i * 3] += 255 * (1 - expf(-1.9f * g)); dsp[i * 3 + 1] += 255 * (1 - expf(-1.9f * g * .22f)); dsp[i * 3 + 2] += 255 * (1 - expf(-1.9f * g * .15f)); } }
}
static float slen(const Shot *s) { return s->type == 0 ? T_IOPEN1 : T_OUT + .02f; }

// ---------- запуск ----------
int main(int ac, char **av) {
    const char *J = getenv("JOB") ? getenv("JOB") : "job", *B = getenv("GEO") ? getenv("GEO") : "bin"; char fn[400], w[32]; snprintf(fn, 400, "%s/masks.bin", J); masks(fn); mSub = -1;
    snprintf(fn, 400, "%s/coarse.bin", B); rc(fn, &Cc); snprintf(fn, 400, "%s/fine.bin", B); rc(fn, &Cf); snprintf(fn, 400, "%s/lights.bin", B); rc(fn, &Cl); snprintf(fn, 400, "%s/lines.bin", B); nline = lines_(fn, &LN);
    snprintf(fn, 400, "%s/job.txt", J); FILE *f = fopen(fn, "r"); if (!f) { perror(fn); return 1; }
    while (fscanf(f, "%31s", w) == 1) { int e = 1;
        if (!strcmp(w, "total")) e = fscanf(f, "%f", &total); else if (!strcmp(w, "speed")) e = fscanf(f, "%f", &SPD); else if (!strcmp(w, "hold")) e = fscanf(f, "%f", &HOLD); else if (!strcmp(w, "logo")) { e = fscanf(f, "%d", &nlogo); if (nlogo > 2) return 1; for (int i = 0; i < nlogo; i++) e = fscanf(f, "%d%f%f", &mLogo[i], &LX[i], &LY[i]); } else if (!strcmp(w, "sub")) e = fscanf(f, "%d", &mSub);
        else if (!strcmp(w, "topic")) { if (ntp > 62) return 1; Topic *p = TP + ntp++; float lo, la; e = fscanf(f, "%f%f%d%d%f%f", &lo, &la, &p->cid, &p->label, &p->D, &p->sz) - 5; p->p = geo(lo, la); }
        else if (!strcmp(w, "shot")) { if (nsh > 62) return 1; Shot *s = SH + nsh++; e = fscanf(f, "%f%d%d%d%d%d", &s->t0, &s->type, &s->a, &s->b, &s->num, &s->nl) - 5; if (s->nl > 4) return 1; for (int i = 0; i < s->nl; i++) e = fscanf(f, "%d", &s->ln[i]); if (s->type && (s->a >= ntp || s->b >= ntp)) return 1; }
        else { fprintf(stderr, "неизвестное слово: %s\n", w); return 1; } if (e < 1) return 1; } fclose(f); stars();
    int a = ac > 1 ? atoi(av[1]) : 0, b = ac > 2 ? atoi(av[2]) : (int)(total * FPS + .5f), st = ac > 3 ? atoi(av[3]) : 1; uint8_t *o = malloc(W * H * 4);
    for (int i = a; i < b; i += st) { float T = i / (float)FPS; const Shot *s = 0; for (int q = 0; q < nsh; q++) if (T >= SH[q].t0 - 1e-4f && T < SH[q].t0 + slen(SH + q) / SPD) s = SH + q;
#ifdef TRACE
        TFR = i; if (s) { CS = (Shot *)s; CT = (T - s->t0) * SPD; if (s->type == 0) intro(s, CT); else hopshot(s, CT); } continue;
#endif
        if (s) { memset(acc, 0, sizeof acc); CS = (Shot *)s; CT = (T - s->t0) * SPD; if (s->type == 0) intro(s, CT); else hopshot(s, CT); } else { memset(al, 0, sizeof al); memset(dsp, 0, sizeof dsp); }
        for (int q = 0; q < W * H; q++) { float *p = dsp + q * 3, m = fmaxf(p[0], fmaxf(p[1], p[2])) / 255, A = cl(fmaxf(al[q], m)), k = A > 1e-4f ? 1 / A : 0; for (int c = 0; c < 3; c++) { float v = p[c] * k + .5f; o[q * 4 + c] = v < 0 ? 0 : v > 255 ? 255 : (uint8_t)v; } o[q * 4 + 3] = (uint8_t)(A * 255 + .5f); }   // свечение кольца добавляет свет — берём его в прозрачность, чтобы обычное наложение не темнило
        if (fwrite(o, W * H * 4, 1, stdout) != 1) return 1; }
    return 0;
}
