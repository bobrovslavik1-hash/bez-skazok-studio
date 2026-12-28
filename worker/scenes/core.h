// core.h — общее для «Перелёта» и сцен: свет, буквы, планета, плёнка. Без видеокарты.
// Свет складывается с большим запасом яркости (HDR), смаз движения — несколько мгновений внутри кадра.
#pragma once
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include <stdint.h>
#ifndef W
#define W 1920
#define H 1080
#endif
#define VT (H > W)
enum { FPS = 30 };
#define PI 3.14159265f
static float SPD = 1;
#define SHUT (.5f / FPS * SPD)
#define FOC (VT ? 1500.f : 1700.f)
typedef struct { float x, y, z; } V3;
typedef struct { float r, g, b; } C3;
typedef struct { int w, h, base, nm, mw[7], mh[7]; uint8_t *mp[7]; } Mask;
typedef struct { V3 c, r, u, f; float F, cx, cy, focus, ap; } Cam;
typedef struct { V3 c; float r; int s, n; } Cell;
typedef struct { int n, nc; Cell *c; float (*p)[4]; } Cloud;
typedef struct { int kind, cid, n; V3 m; float r; V3 *p; } Line;
static float acc[H * W * 3], lay[H * W * 4], dsp[H * W * 3], al[H * W];
static int ly0 = H, ly1 = 0;
static Mask *MK; static int nmask;
static Cloud Cc, Cf, Cl; static Line *LN; static int nline;
static const C3 RED = {.898f, .224f, .208f}, WHITE = {.955f, .945f, .92f};
#ifdef TRACE          /* 28.12: программа не рисует, а пишет, когда и где стоит каждая надпись, значок и картинка — times.py */
#define DRY 1
static int TFR; static void tr(int id, float a, float x0, float y0, float x1, float y1) { if (a > .001f && x1 > x0 && y1 > y0) printf("%d %d %.4f %.1f %.1f %.1f %.1f\n", TFR, id, a, x0, y0, x1, y1); }
#else
#define DRY 0
#define tr(...) ((void)0)
#endif

// ---------- математика ----------
static inline float cl(float x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
static inline float lin(float a, float b, float x) { return cl((x - a) / (b - a)); }
static inline float ss(float a, float b, float x) { x = lin(a, b, x); return x * x * (3 - 2 * x); }
static inline float mx(float a, float b, float t) { return a + (b - a) * t; }
static inline float eo(float x, float p) { return 1 - powf(1 - cl(x), p); }
static inline float ei(float x, float p) { return powf(cl(x), p); }
static inline float s5(float x) { x = cl(x); return x * x * x * (x * (x * 6 - 15) + 10); }
static inline float eio_(float x) { x = cl(x); return x < .5f ? 4 * x * x * x : 1 - powf(2 - 2 * x, 3) / 2; }
static inline float hit(float t, float t0, float k) { return t < t0 ? 0 : expf(-(t - t0) * k); }
static inline V3 v3(float x, float y, float z) { return (V3){x, y, z}; }
static inline V3 add(V3 a, V3 b) { return v3(a.x + b.x, a.y + b.y, a.z + b.z); }
static inline V3 sub(V3 a, V3 b) { return v3(a.x - b.x, a.y - b.y, a.z - b.z); }
static inline V3 mul(V3 a, float s) { return v3(a.x * s, a.y * s, a.z * s); }
static inline float dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline V3 cross(V3 a, V3 b) { return v3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x); }
static inline V3 nrm(V3 a) { return mul(a, 1 / sqrtf(dot(a, a) + 1e-20f)); }
static inline C3 cx(C3 a, C3 b, float t) { return (C3){mx(a.r, b.r, t), mx(a.g, b.g, t), mx(a.b, b.b, t)}; }
static uint32_t sd = 2463534242u;
static inline float rnd(void) { sd ^= sd << 13; sd ^= sd >> 17; sd ^= sd << 5; return (sd >> 8) / 16777216.f; }
static inline float gau(void) { return sqrtf(-2 * logf(rnd() + 1e-7f)) * cosf(2 * PI * rnd()); }
static V3 geo(float lon, float lat) { lon *= PI / 180; lat *= PI / 180; return v3(cosf(lat) * cosf(lon), cosf(lat) * sinf(lon), sinf(lat)); }
static inline float ang(V3 a, V3 b) { return acosf(fmaxf(-1, fminf(1, dot(a, b)))); }
static V3 slerp(V3 a, V3 b, float t) { float w = ang(a, b), s = sinf(w); if (s < 1e-4f) return nrm(add(mul(a, 1 - t), mul(b, t))); return add(mul(a, sinf((1 - t) * w) / s), mul(b, sinf(t * w) / s)); }

// ---------- свет ----------
static inline void spl(float x, float y, float r0, float coc, float L, C3 c) {
    if (DRY) return;
    float r = sqrtf(r0 * r0 + coc * coc), a = r > .75f ? r - .75f : 0, b = r + .75f;
    if (x < -b || y < -b || x > W + b || y > H + b || L <= 0) return;
    float ab = 1 / (b - a), fl = a * a + 2 * ab * (b * b * b / 6 - (b * a * a / 2 - a * a * a / 3)); L *= r0 * r0 / fl;
    int x0 = (int)ceilf(x - b - .5f), x1 = (int)floorf(x + b - .5f), y0 = (int)ceilf(y - b - .5f), y1 = (int)floorf(y + b - .5f);
    if (x0 < 0) x0 = 0; if (y0 < 0) y0 = 0; if (x1 >= W) x1 = W - 1; if (y1 >= H) y1 = H - 1;
    for (int j = y0; j <= y1; j++) { float dy = j + .5f - y; float *p = acc + (j * W + x0) * 3;
        for (int i = x0; i <= x1; i++, p += 3) { float dx = i + .5f - x, w = (b - sqrtf(dx * dx + dy * dy)) * ab; if (w <= 0) continue; if (w > 1) w = 1; w *= L; p[0] += w * c.r; p[1] += w * c.g; p[2] += w * c.b; } }
}
static void glow(float x, float y, float R, float L, C3 c) {
    if (DRY) return;
    int x0 = (int)fmaxf(0, x - R), x1 = (int)fminf(W - 1, x + R), y0 = (int)fmaxf(0, y - R), y1 = (int)fminf(H - 1, y + R);
    for (int j = y0; j <= y1; j++) for (int i = x0; i <= x1; i++) { float d = ((i + .5f - x) * (i + .5f - x) + (j + .5f - y) * (j + .5f - y)) / (R * R), w = 1 - d; if (w <= 0) continue; w = w * w * w * w * L; float *p = acc + (j * W + i) * 3; p[0] += w * c.r; p[1] += w * c.g; p[2] += w * c.b; }
}
static void seg(float x0, float y0, float x1, float y1, float r, float coc, float L, C3 c) {
    if (DRY) return;
    float d = hypotf(x1 - x0, y1 - y0); if ((x0 < -60 && x1 < -60) || (x0 > W + 60 && x1 > W + 60) || (y0 < -60 && y1 < -60) || (y0 > H + 60 && y1 > H + 60)) return;
    int n = (int)(d / .9f) + 1; if (n > 2600) n = 2600; L *= d / n * .62f / r;
    for (int i = 0; i < n; i++) { float t = (i + .5f) / n; spl(mx(x0, x1, t), mx(y0, y1, t), r, coc, L, c); }
}
static inline int prj(const Cam *k, V3 p, float *x, float *y, float *d) { V3 v = sub(p, k->c); float z = dot(v, k->f); if (z < .004f) return 0; float s = k->F / z; *x = k->cx + dot(v, k->r) * s; *y = k->cy - dot(v, k->u) * s; *d = z; return 1; }
static inline float cocf(const Cam *k, float z) { return k->ap * fabsf(1 - k->focus / z); }
static int hid(const Cam *k, V3 p) { V3 d = sub(p, k->c); float a = dot(d, d), b = dot(k->c, d), c = dot(k->c, k->c) - 1, q = b * b - a * c; if (q <= 0) return 0; float t = (-b - sqrtf(q)) / a; return t > 0 && t < .9995f; }

// ---------- буквы (слой поверх, цвета — как на экране) ----------
static inline float smp(const Mask *m, int l, float x, float y) {
    const uint8_t *p = m->mp[l]; int w = m->mw[l], h = m->mh[l]; float k = 1.f / (1 << l); x = x * k - .5f; y = y * k - .5f; int i = (int)floorf(x), j = (int)floorf(y); if (i < -1 || j < -1 || i >= w || j >= h) return 0; float fx = x - i, fy = y - j;
#define P(a, b) ((a) < 0 || (b) < 0 || (a) >= w || (b) >= h ? 0.f : (float)p[(b) * w + (a)])
    return ((P(i, j) * (1 - fx) + P(i + 1, j) * fx) * (1 - fy) + (P(i, j + 1) * (1 - fx) + P(i + 1, j + 1) * fx) * fy) / 255.f;
}
static void put(int id, float x, float y, float s, C3 c, float a, float c0, float c1) {
    if (id < 0 || a <= .001f) return; const Mask *m = &MK[id]; float top = y - m->base * s, q0 = s; if (DRY) { float q = fmaxf(top, c0), e = fminf(top + m->h * s, c1); tr(id, a * cl((e - q) / (m->h * s)), x, q, x + m->w * s, e); return; } int l = 0; while (q0 < .62f && l < m->nm - 1) q0 *= 2, l++;
    int x0 = (int)fmaxf(0, floorf(x)), x1 = (int)fminf(W - 1, ceilf(x + m->w * s)), y0 = (int)fmaxf(fmaxf(0, c0 - 1), floorf(top)), y1 = (int)fminf(fminf(H - 1, c1 + 1), ceilf(top + m->h * s));
    if (y1 < y0 || x1 < x0) return; if (y0 < ly0) ly0 = y0; if (y1 >= ly1) ly1 = y1 + 1;
    for (int j = y0; j <= y1; j++) { float v = (j + .5f - top) / s, k = a * cl(j + 1 - c0) * cl(c1 - j); float *q = lay + (j * W + x0) * 4; for (int i = x0; i <= x1; i++, q += 4) { float w = smp(m, l, (i + .5f - x) / s, v) * k; if (w > 0) { q[0] += c.r * w; q[1] += c.g * w; q[2] += c.b * w; q[3] += w; } } }
}
#define ALL -9, H + 9
static void flushl(void) { if (DRY) return;                                                                     // слой букв — на готовую картинку
    for (int i = ly0 * W; i < ly1 * W; i++) { float *q = lay + i * 4; if (q[3] <= 0) continue; float a = fminf(1, q[3]), k = 1 - a, *p = dsp + i * 3; p[0] = p[0] * k + q[0] * 255; p[1] = p[1] * k + q[1] * 255; p[2] = p[2] * k + q[2] * 255; al[i] = 1 - (1 - al[i]) * k; }
    if (ly1 > ly0) memset(lay + ly0 * W * 4, 0, (size_t)(ly1 - ly0) * W * 16); ly0 = H; ly1 = 0;
}

// ---------- планета ----------
static V3 STAR[2600]; static float SBR[2600]; static V3 SUN;
static void frame3(V3 T, float D, float tilt, float hd, float roll, float px, float py, float ap, Cam *k) {
    V3 up = T, no = nrm(sub(v3(0, 0, 1), mul(T, T.z))), ea = cross(no, up), dir = add(mul(no, cosf(hd)), mul(ea, sinf(hd)));
    k->c = add(T, mul(add(mul(up, cosf(tilt)), mul(dir, -sinf(tilt))), D)); k->f = nrm(sub(T, k->c)); k->r = cross(dir, up); k->u = cross(k->r, k->f);
    V3 r = add(mul(k->r, cosf(roll)), mul(k->u, sinf(roll))), u = sub(mul(k->u, cosf(roll)), mul(k->r, sinf(roll))); k->r = r; k->u = u; k->F = FOC; k->cx = px; k->cy = py; k->focus = D; k->ap = ap;
}
static V3 sunat(V3 T) { V3 no = nrm(sub(v3(0, 0, 1), mul(T, T.z))), ea = cross(no, T); return nrm(add(add(mul(T, -.56f), mul(ea, -.62f)), mul(no, .55f))); }
static void earth(const Cam *k, float br) {
    if (DRY) return;
    float cc = dot(k->c, k->c) - 1;
    for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) {
        V3 d = nrm(add(add(k->f, mul(k->r, (i + .5f - k->cx) / k->F)), mul(k->u, (k->cy - j - .5f) / k->F))); float b = dot(k->c, d), ds = b * b - cc, cov = cl(.5f + ds * k->F / (2 * fmaxf(.02f, -b))); if (b > 0) cov = 0; float r = .0028f, g = .0036f, bl = .0052f;
        if (cov < 1 && b < 0) { V3 n = add(k->c, mul(d, -b)); float h = sqrtf(dot(n, n)), day = dot(n, SUN) / h; h = fmaxf(0, h - 1); float s = ss(-.42f, .42f, day), g1 = (expf(-h / .010f) * 1.05f + expf(-h / .05f) * .17f) * br, wr = expf(-powf((day + .06f) / .16f, 2)); g1 *= .06f + 1.25f * s; r += g1 * mx(.16f, .95f, wr * .75f); g += g1 * mx(.42f, .46f, wr); bl += g1 * mx(.95f, .26f, wr * .85f); }
        if (cov > 0) { float q = sqrtf(fmaxf(0, ds)); V3 n = add(k->c, mul(d, -b - q)); float day = dot(n, SUN), cv = -dot(n, d), fr = powf(1 - cl(cv), 3.2f), s = ss(-.12f, .55f, day), s2 = ss(-.45f, .3f, day), wr = expf(-powf((day + .04f) / .13f, 2));
            float R = .0042f + .026f * s + fr * (.02f + .22f * s2 * mx(.3f, 2.2f, wr)), G = .0062f + .058f * s + fr * (.05f + .44f * s2), B = .0098f + .11f * s + fr * (.10f + .82f * s2 * mx(1, .45f, wr)); r = mx(r, R * br, cov); g = mx(g, G * br, cov); bl = mx(bl, B * br, cov); }
        float *p = acc + (j * W + i) * 3; p[0] = r; p[1] = g; p[2] = bl; }
}
static int cellv(const Cam *k, const Cell *c, float rh) { float d = sqrtf(dot(k->c, k->c)), a = ang(c->c, mul(k->c, 1 / d)); if (a > rh + c->r) return 0; V3 v = sub(c->c, k->c); float z = dot(v, k->f); if (z < c->r * 1.2f) return 1; float s = k->F / z, x = k->cx + dot(v, k->r) * s, y = k->cy - dot(v, k->u) * s, m = c->r * s * 1.5f + 60; return x > -m && x < W + m && y > -m && y < H + m; }

static struct { float land, fine, lights, border, roads, rivers, bg; int minsub; } WO = {1, 1, 1, 1, 1, 1, 1, 4};
static void (*XTRA)(const Cam *, float, float) = 0;
typedef struct { int cid; V3 c; float R, a; } Hi;                                              // подсветка страны: волна от города
static void world(void (*cam)(float, Cam *), float t, float br, const Hi *hi, int nh) {
    Cam k; cam(t + SHUT / 2, &k); if (DRY) { if (XTRA) XTRA(&k, t, 1); return; } earth(&k, br); Cam k2; cam(t + SHUT, &k2); Cam k1; cam(t, &k1);
    float alt = sqrtf(dot(k.c, k.c)) - 1, wf = 1 - ss(.42f, .95f, alt), wl = 1 - ss(.75f, 1.7f, alt), ne = 1 - ss(.15f, 1.5f, alt), dn = fminf(1, powf(2.6f / alt, 1.1f)); V3 f1 = k1.f, f2 = k2.f; float mv = ang(f1, f2) * k.F + hypotf(dot(sub(k2.c, k1.c), k.r), dot(sub(k2.c, k1.c), k.u)) * k.F / k.focus; int N = mv > 60 ? 18 : mv > 25 ? 12 : mv > 6 ? 7 : WO.minsub; float w = br / N;
    for (int s = 0; s < N; s++) { float tt = t + (s + .5f) * SHUT / N, x, y, z, x2, y2, z2; cam(tt, &k); float cd = sqrtf(dot(k.c, k.c)), rh = acosf(1 / cd);
        for (int i = 0; i < 2600; i++) { V3 d = STAR[i]; float f = dot(d, k.f); if (f < .1f) continue; float b = dot(k.c, d); if (b < 0 && b * b > cd * cd - 1) continue; spl(k.cx + k.F * dot(d, k.r) / f, k.cy - k.F * dot(d, k.u) / f, .62f, 0, SBR[i] / N, (C3){.8f, .9f, 1.f}); }
        if (wf < 1) for (int c = 0; c < Cc.nc; c++) if (cellv(&k, &Cc.c[c], rh)) for (int i = Cc.c[c].s, e = i + Cc.c[c].n; i < e; i++) { float *q = Cc.p[i]; V3 p = v3(q[0], q[1], q[2]); if (dot(p, k.c) < 1.004f || !prj(&k, p, &x, &y, &z)) continue; float day = ss(-.10f, .5f, dot(p, SUN)), L = (.17f + .50f * day) * (1 - .92f * wf) * dn * WO.land; spl(x, y, sqrtf(.30f + powf(.00115f * k.F / z, 2)), cocf(&k, z), L * w, cx((C3){.30f, .46f, .62f}, (C3){.62f, .78f, .80f}, day)); }
        if (wf > 0) for (int c = 0; c < Cf.nc; c++) if (cellv(&k, &Cf.c[c], rh)) for (int i = Cf.c[c].s, e = i + Cf.c[c].n; i < e; i++) { float *q = Cf.p[i]; V3 p = v3(q[0], q[1], q[2]); if (dot(p, k.c) < 1.0015f || !prj(&k, p, &x, &y, &z)) continue; float L = .21f * WO.fine, u = 0; for (int h = 0; h < nh; h++) if ((int)q[3] == hi[h].cid) { float d = ang(p, hi[h].c), v = cl((hi[h].R - d) / .02f) * hi[h].a; u = fmaxf(u, v); L += v * (.46f + 2.0f * expf(-powf((hi[h].R - d - .012f) / .014f, 2))); }
            spl(x, y, fminf(sqrtf(.13f + powf(.00048f * k.F / z, 2)), 2.5f), cocf(&k, z), L * wf * w, cx((C3){.42f, .55f, .66f}, (C3){1.f, .80f, .60f}, u)); }
        if (wl > 0) for (int l = 0; l < nline; l++) { Line *g = LN + l; Cell ce = {g->m, g->r, 0, 0}; if (!cellv(&k, &ce, rh)) continue; int kd = g->kind; float u = 0, R = 0; V3 hc = {0, 0, 0}; if (kd == 0) for (int h = 0; h < nh; h++) if (g->cid == hi[h].cid) u = hi[h].a, R = hi[h].R, hc = hi[h].c; if (kd == 3 && alt > .75f) continue;
            float L0 = (kd == 2 ? .20f * WO.rivers : kd == 3 ? .070f * WO.roads : .27f * WO.border) * wl * w; if (L0 <= 0 && u <= 0) continue; C3 c0 = kd == 2 ? (C3){.12f, .36f, .62f} : kd == 3 ? (C3){.95f, .52f, .20f} : (C3){.55f, .68f, .78f}; int ok = 0; x = y = 0;
            for (int i = 0; i < g->n; i++) { int v = dot(g->p[i], k.c) > 1.001f && prj(&k, g->p[i], &x2, &y2, &z2); if (v && ok) { if (u > 0) { float d = ang(g->p[i], hc), q = cl((R - d) / .02f) * u; if (q > 0) { seg(x, y, x2, y2, 1.15f, cocf(&k, z2), w * q * (1.35f + 5 * expf(-powf((R - d - .012f) / .014f, 2))), (C3){1, .90f, .80f}); } else seg(x, y, x2, y2, .75f, cocf(&k, z2), L0, c0); } else seg(x, y, x2, y2, .75f, cocf(&k, z2), L0, c0); } ok = v; x = x2; y = y2; } }
        if (WO.lights > 0) for (int c = 0; c < Cl.nc; c++) if (cellv(&k, &Cl.c[c], rh)) for (int i = Cl.c[c].s, e = i + Cl.c[c].n; i < e; i++) { float *q = Cl.p[i]; V3 p = v3(q[0], q[1], q[2]); if (dot(p, k.c) < 1.001f || !prj(&k, p, &x, &y, &z)) continue; float ni = 1 - ss(-.16f, .16f, dot(p, SUN)); if (ni <= 0) continue; spl(x, y, sqrtf(.27f + powf(fminf(1.7f, .00016f * k.F / z), 2)), cocf(&k, z), q[3] * ni * mx(.40f, 1.0f, ne) * w * WO.lights, (C3){1.f, .62f, .26f}); }
        if (XTRA) XTRA(&k, tt, 1.f / N);
    }
}
static void ring3(const Cam *k, V3 c, float R, float r, float L, C3 col) { V3 e1 = nrm(cross(c, v3(0, 0, 1))), e2 = cross(c, e1); int ok = 0; float x = 0, y = 0, x2, y2, z2; for (int i = 0; i <= 90; i++) { float q = i * 2 * PI / 90; V3 p = nrm(add(c, add(mul(e1, R * cosf(q)), mul(e2, R * sinf(q))))); int v = dot(p, k->c) > 1.002f && prj(k, p, &x2, &y2, &z2); if (v && ok) seg(x, y, x2, y2, r, 0, L, col); ok = v; x = x2; y = y2; } }
static void arc(const Cam *k, V3 a, V3 b, float hu, float ht, float fade, float r, float w) {   // дуга с ярким наконечником
    float d = ang(a, b); int n = 120 + (int)(d * 300), ok = 0; float x = 0, y = 0, x2, y2, z2;
    for (int i = 0; i <= n; i++) { float q = (float)i / n; if (q > hu) break; V3 p = mul(slerp(a, b, q), 1.0006f + ht * powf(fmaxf(1e-6f, sinf(PI * q)), .9f)); int v = prj(k, p, &x2, &y2, &z2) && !hid(k, p); float hl = expf(-(hu - q) / .10f); if (v && ok) seg(x, y, x2, y2, r, 0, (.75f + 6.5f * hl) * fade * w, cx((C3){1, .10f, .07f}, (C3){1, .56f, .42f}, hl)); ok = v; x = x2; y = y2; }
}

// ---------- готовая картинка: ореолы, виньетка, кривая, зерно ----------
static void post(int f) {
    if (DRY) return;
    enum { LV = 6 }; static float *b[LV + 1]; int w[LV + 1], h[LV + 1]; w[0] = W; h[0] = H; for (int l = 1; l <= LV; l++) { w[l] = (w[l - 1] + 1) / 2; h[l] = (h[l - 1] + 1) / 2; }
    if (!b[1]) for (int l = 1; l <= LV; l++) b[l] = malloc((size_t)w[l] * h[l] * 12);
    for (int j = 0; j < h[1]; j++) for (int i = 0; i < w[1]; i++) for (int c = 0; c < 3; c++) { int i2 = i * 2 + 1 < W ? i * 2 + 1 : i * 2, j2 = j * 2 + 1 < H ? j * 2 + 1 : j * 2; float v = (acc[(j * 2 * W + i * 2) * 3 + c] + acc[(j * 2 * W + i2) * 3 + c] + acc[(j2 * W + i * 2) * 3 + c] + acc[(j2 * W + i2) * 3 + c]) * .25f, k = v > .98f ? v - .98f : 0; b[1][(j * w[1] + i) * 3 + c] = fminf(12, k * 1.15f + v * .035f); }
    for (int l = 2; l <= LV; l++) for (int j = 0; j < h[l]; j++) for (int i = 0; i < w[l]; i++) for (int c = 0; c < 3; c++) { float s = 0, n = 0; for (int q = -1; q <= 2; q++) for (int p = -1; p <= 2; p++) { int x = i * 2 + p, y = j * 2 + q; if (x < 0 || y < 0 || x >= w[l - 1] || y >= h[l - 1]) continue; float k = (p == 0 || p == 1 ? 3 : 1) * (q == 0 || q == 1 ? 3 : 1); s += k * b[l - 1][(y * w[l - 1] + x) * 3 + c]; n += k; } b[l][(j * w[l] + i) * 3 + c] = s / n; }
    static const float WT[LV + 1] = {0, .30f, .34f, .36f, .36f, .34f, .30f};
    for (int l = LV; l > 1; l--) for (int j = 0; j < h[l - 1]; j++) for (int i = 0; i < w[l - 1]; i++) { float x = (i + .5f) / 2 - .5f, y = (j + .5f) / 2 - .5f; int x0 = (int)floorf(x), y0 = (int)floorf(y); float fx = x - x0, fy = y - y0; int x1 = x0 + 1 < w[l] ? x0 + 1 : w[l] - 1, y1 = y0 + 1 < h[l] ? y0 + 1 : h[l] - 1; if (x0 < 0) x0 = 0; if (y0 < 0) y0 = 0;
        for (int c = 0; c < 3; c++) { float v = (b[l][(y0 * w[l] + x0) * 3 + c] * (1 - fx) + b[l][(y0 * w[l] + x1) * 3 + c] * fx) * (1 - fy) + (b[l][(y1 * w[l] + x0) * 3 + c] * (1 - fx) + b[l][(y1 * w[l] + x1) * 3 + c] * fx) * fy; float *d = &b[l - 1][(j * w[l - 1] + i) * 3 + c]; *d = *d * WT[l - 1] + v * (l == LV ? WT[LV] : 1); } }
    static float gm[4098]; if (gm[4096] < 1) { for (int i = 0; i <= 4096; i++) { float x = i / 4096.f; x = x < .0031308f ? 12.92f * x : 1.055f * powf(x, 1 / 2.4f) - .055f; gm[i] = x * 255; } gm[4097] = 255; }
    uint32_t s = 88172645u + f * 2654435761u; if (!s) s = 1; const float M = W > H ? W : H;
    for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float dx = (i - W / 2) / M * 1.78f, dy = (j - H / 2) / M * 1.78f, r2 = dx * dx + dy * dy, vg = 1 - .26f * r2, u = (i + .5f) / 2 - .5f, q = (j + .5f) / 2 - .5f; int u0 = u < 0 ? 0 : (int)u, q0 = q < 0 ? 0 : (int)q, u1 = u0 + 1 < w[1] ? u0 + 1 : u0, q1 = q0 + 1 < h[1] ? q0 + 1 : q0; float fu = u - u0, fq = q - q0; if (fu < 0) fu = 0; if (fq < 0) fq = 0;
        s ^= s << 13; s ^= s >> 17; s ^= s << 5; float n = ((int)(s & 1023) + (int)((s >> 10) & 1023) - 1023) / 1023.f;
        for (int c = 0; c < 3; c++) { float g = (b[1][(q0 * w[1] + u0) * 3 + c] * (1 - fu) + b[1][(q0 * w[1] + u1) * 3 + c] * fu) * (1 - fq) + (b[1][(q1 * w[1] + u0) * 3 + c] * (1 - fu) + b[1][(q1 * w[1] + u1) * 3 + c] * fu) * fq, v = (acc[(j * W + i) * 3 + c] + g * (c == 0 ? .62f : c == 1 ? .50f : .47f)) * vg, x = 1 - expf(-1.92f * v); x = x * (.93f + .07f * x); float qf = cl(x) * 4096; int e = (int)qf; dsp[(j * W + i) * 3 + c] = gm[e] + (gm[e + 1] - gm[e]) * (qf - e) + n * 2.f; } }
}

static void rc(const char *fn, Cloud *q) { FILE *f = fopen(fn, "rb"); if (!f || fread(&q->n, 4, 1, f) != 1 || fread(&q->nc, 4, 1, f) != 1) { perror(fn); exit(1); } q->c = malloc(q->nc * sizeof(Cell)); q->p = malloc((size_t)q->n * 16); if (fread(q->c, sizeof(Cell), q->nc, f) != (size_t)q->nc || fread(q->p, 16, q->n, f) != (size_t)q->n) exit(1); fclose(f); }
static void masks(const char *fn) {
    FILE *f = fopen(fn, "rb"); if (!f || fread(&nmask, 4, 1, f) != 1) { perror(fn); exit(1); } MK = calloc(nmask + 1, sizeof(Mask));
    for (int i = 0; i < nmask; i++) { int q[3]; if (fread(q, 4, 3, f) != 3) exit(1); Mask *m = MK + i; m->w = m->mw[0] = q[0]; m->h = m->mh[0] = q[1]; m->base = q[2]; m->mp[0] = malloc((size_t)q[0] * q[1]); if (!fread(m->mp[0], (size_t)q[0] * q[1], 1, f)) exit(1); m->nm = 1;
        for (int l = 1; l < 7 && m->mw[l - 1] > 8 && m->mh[l - 1] > 8; l++) { int w = m->mw[l - 1] / 2, h = m->mh[l - 1] / 2, sw = m->mw[l - 1]; const uint8_t *s = m->mp[l - 1]; m->mw[l] = w; m->mh[l] = h; m->mp[l] = malloc((size_t)w * h); for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) m->mp[l][y * w + x] = (s[y * 2 * sw + x * 2] + s[y * 2 * sw + x * 2 + 1] + s[(y * 2 + 1) * sw + x * 2] + s[(y * 2 + 1) * sw + x * 2 + 1] + 2) / 4; m->nm++; } }
    fclose(f);
}
static int lines_(const char *fn, Line **out) { FILE *f = fopen(fn, "rb"); int n; if (!f || fread(&n, 4, 1, f) != 1) { perror(fn); exit(1); } Line *L = malloc(n * sizeof(Line)); for (int i = 0; i < n; i++) { Line *l = L + i; int q[3]; if (fread(q, 4, 3, f) != 3 || fread(&l->m, 16, 1, f) != 1) exit(1); l->kind = q[0]; l->cid = q[1]; l->n = q[2]; l->p = malloc(l->n * 12); if (fread(l->p, 12, l->n, f) != (size_t)l->n) exit(1); } fclose(f); *out = L; return n; }
static void stars(void) { for (int i = 0; i < 2600; i++) { STAR[i] = nrm(v3(gau(), gau(), gau())); SBR[i] = .10f + 1.5f * powf(rnd(), 7); } }
