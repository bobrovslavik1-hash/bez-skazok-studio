// hop.c — «Перелёт»: заставка выпуска и переход между темами. Рисует по заданию (job.txt): какие темы, где они на планете, какие заголовки.
// Без видеокарты. ./hop кадр0 кадр1 [шаг] > кадры rgb24 (или rgba, если в задании нет ведущего).
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include <stdint.h>
#ifndef W
#define W 1920
#define H 1080
#endif
enum { FPS = 30, NP = 150000 };
#define PI 3.14159265f
static float SPD = 1;                                                                          // скорость: у коротких переход быстрее
#define SHUT (.5f / FPS * SPD)
#define FOC (H > W ? 1500.f : 1700.f)
typedef struct { float x, y, z; } V3;
typedef struct { float r, g, b; } C3;
typedef struct { int w, h, base, nm, mw[7], mh[7]; uint8_t *mp[7]; } Mask;
typedef struct { V3 c, r, u, f; float F, cx, cy, focus, ap; } Cam;
typedef struct { V3 c; float r; int s, n; } Cell;
typedef struct { int n, nc; Cell *c; float (*p)[4]; } Cloud;
typedef struct { int kind, cid, n; V3 m; float r; V3 *p; } Line;
typedef struct { V3 p; int cid, label; float D, sz; } Topic;
typedef struct { int type, a, b, num, nl, ln[4]; float t0; } Shot;                             // type: 0 — заставка, 1 — перелёт, 2 — итог (вся планета)
typedef struct { float t0, t1; int m; } Sub;

static float acc[H * W * 3], lay[H * W * 4], dsp[H * W * 3], al[H * W], rgl[H * W];
static uint8_t *host; static int ly0 = H, ly1 = 0;
static Mask *MK; static int nmask;
static Cloud Cc, Cf, Cl; static Line *LN; static int nline;
static Topic TP[40]; static int ntp; static Shot SH[40]; static int nsh; static Sub SB_[40]; static int nsb;
static int mLogo[2], mSub, mNum[12], nlogo; static float total; static int rgba, MD0;
static const C3 RED = {.898f, .224f, .208f}, WHITE = {.955f, .945f, .92f};

// ---------- математика ----------
static inline float cl(float x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
static inline float lin(float a, float b, float x) { return cl((x - a) / (b - a)); }
static inline float ss(float a, float b, float x) { x = lin(a, b, x); return x * x * (3 - 2 * x); }
static inline float mx(float a, float b, float t) { return a + (b - a) * t; }
static inline float eo(float x, float p) { return 1 - powf(1 - cl(x), p); }
static inline float ei(float x, float p) { return powf(cl(x), p); }
static inline float s5(float x) { x = cl(x); return x * x * x * (x * (x * 6 - 15) + 10); }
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
    float r = sqrtf(r0 * r0 + coc * coc), a = r > .75f ? r - .75f : 0, b = r + .75f;
    if (x < -b || y < -b || x > W + b || y > H + b || L <= 0) return;
    float ab = 1 / (b - a), fl = a * a + 2 * ab * (b * b * b / 6 - (b * a * a / 2 - a * a * a / 3)); L *= r0 * r0 / fl;
    int x0 = (int)ceilf(x - b - .5f), x1 = (int)floorf(x + b - .5f), y0 = (int)ceilf(y - b - .5f), y1 = (int)floorf(y + b - .5f);
    if (x0 < 0) x0 = 0; if (y0 < 0) y0 = 0; if (x1 >= W) x1 = W - 1; if (y1 >= H) y1 = H - 1;
    for (int j = y0; j <= y1; j++) { float dy = j + .5f - y; float *p = acc + (j * W + x0) * 3;
        for (int i = x0; i <= x1; i++, p += 3) { float dx = i + .5f - x, w = (b - sqrtf(dx * dx + dy * dy)) * ab; if (w <= 0) continue; if (w > 1) w = 1; w *= L; p[0] += w * c.r; p[1] += w * c.g; p[2] += w * c.b; } }
}
static void glow(float x, float y, float R, float L, C3 c) {
    int x0 = (int)fmaxf(0, x - R), x1 = (int)fminf(W - 1, x + R), y0 = (int)fmaxf(0, y - R), y1 = (int)fminf(H - 1, y + R);
    for (int j = y0; j <= y1; j++) for (int i = x0; i <= x1; i++) { float d = ((i + .5f - x) * (i + .5f - x) + (j + .5f - y) * (j + .5f - y)) / (R * R), w = 1 - d; if (w <= 0) continue; w = w * w * w * w * L; float *p = acc + (j * W + i) * 3; p[0] += w * c.r; p[1] += w * c.g; p[2] += w * c.b; }
}
static void seg(float x0, float y0, float x1, float y1, float r, float coc, float L, C3 c) {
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
    if (id < 0 || a <= .001f) return; const Mask *m = &MK[id]; float top = y - m->base * s, q0 = s; int l = 0; while (q0 < .62f && l < m->nm - 1) q0 *= 2, l++;
    int x0 = (int)fmaxf(0, floorf(x)), x1 = (int)fminf(W - 1, ceilf(x + m->w * s)), y0 = (int)fmaxf(fmaxf(0, c0 - 1), floorf(top)), y1 = (int)fminf(fminf(H - 1, c1 + 1), ceilf(top + m->h * s));
    if (y1 < y0 || x1 < x0) return; if (y0 < ly0) ly0 = y0; if (y1 >= ly1) ly1 = y1 + 1;
    for (int j = y0; j <= y1; j++) { float v = (j + .5f - top) / s, k = a * cl(j + 1 - c0) * cl(c1 - j); float *q = lay + (j * W + x0) * 4; for (int i = x0; i <= x1; i++, q += 4) { float w = smp(m, l, (i + .5f - x) / s, v) * k; if (w > 0) { q[0] += c.r * w; q[1] += c.g * w; q[2] += c.b * w; q[3] += w; } } }
}
#define ALL -9, H + 9
static void flushl(void) {                                                                     // слой букв — на готовую картинку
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
    float cc = dot(k->c, k->c) - 1;
    for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) {
        V3 d = nrm(add(add(k->f, mul(k->r, (i + .5f - k->cx) / k->F)), mul(k->u, (k->cy - j - .5f) / k->F))); float b = dot(k->c, d), ds = b * b - cc, cov = cl(.5f + ds * k->F / (2 * fmaxf(.02f, -b))); if (b > 0) cov = 0; float r = .0028f, g = .0036f, bl = .0052f;
        if (cov < 1 && b < 0) { V3 n = add(k->c, mul(d, -b)); float h = sqrtf(dot(n, n)), day = dot(n, SUN) / h; h = fmaxf(0, h - 1); float s = ss(-.42f, .42f, day), g1 = (expf(-h / .010f) * 1.05f + expf(-h / .05f) * .17f) * br, wr = expf(-powf((day + .06f) / .16f, 2)); g1 *= .06f + 1.25f * s; r += g1 * mx(.16f, .95f, wr * .75f); g += g1 * mx(.42f, .46f, wr); bl += g1 * mx(.95f, .26f, wr * .85f); }
        if (cov > 0) { float q = sqrtf(fmaxf(0, ds)); V3 n = add(k->c, mul(d, -b - q)); float day = dot(n, SUN), cv = -dot(n, d), fr = powf(1 - cl(cv), 3.2f), s = ss(-.12f, .55f, day), s2 = ss(-.45f, .3f, day), wr = expf(-powf((day + .04f) / .13f, 2));
            float R = .0042f + .026f * s + fr * (.02f + .22f * s2 * mx(.3f, 2.2f, wr)), G = .0062f + .058f * s + fr * (.05f + .44f * s2), B = .0098f + .11f * s + fr * (.10f + .82f * s2 * mx(1, .45f, wr)); r = mx(r, R * br, cov); g = mx(g, G * br, cov); bl = mx(bl, B * br, cov); }
        float *p = acc + (j * W + i) * 3; p[0] = r; p[1] = g; p[2] = bl; }
}
static int cellv(const Cam *k, const Cell *c, float rh) { float d = sqrtf(dot(k->c, k->c)), a = ang(c->c, mul(k->c, 1 / d)); if (a > rh + c->r) return 0; V3 v = sub(c->c, k->c); float z = dot(v, k->f); if (z < c->r * 1.2f) return 1; float s = k->F / z, x = k->cx + dot(v, k->r) * s, y = k->cy - dot(v, k->u) * s, m = c->r * s * 1.5f + 60; return x > -m && x < W + m && y > -m && y < H + m; }

typedef struct { int cid; V3 c; float R, a; } Hi;                                              // подсветка страны: волна от города
static void world(void (*cam)(float, Cam *), float t, float br, const Hi *hi, int nh) {
    Cam k; cam(t + SHUT / 2, &k); earth(&k, br); Cam k2; cam(t + SHUT, &k2); Cam k1; cam(t, &k1);
    float alt = sqrtf(dot(k.c, k.c)) - 1, wf = 1 - ss(.42f, .95f, alt), wl = 1 - ss(.75f, 1.7f, alt), ne = 1 - ss(.15f, 1.5f, alt), dn = fminf(1, powf(2.6f / alt, 1.1f)); V3 f1 = k1.f, f2 = k2.f; float mv = ang(f1, f2) * k.F + hypotf(dot(sub(k2.c, k1.c), k.r), dot(sub(k2.c, k1.c), k.u)) * k.F / k.focus; int N = mv > 60 ? 18 : mv > 25 ? 12 : mv > 6 ? 7 : 4; float w = br / N;
    for (int s = 0; s < N; s++) { float tt = t + (s + .5f) * SHUT / N, x, y, z, x2, y2, z2; cam(tt, &k); float cd = sqrtf(dot(k.c, k.c)), rh = acosf(1 / cd);
        for (int i = 0; i < 2600; i++) { V3 d = STAR[i]; float f = dot(d, k.f); if (f < .1f) continue; float b = dot(k.c, d); if (b < 0 && b * b > cd * cd - 1) continue; spl(k.cx + k.F * dot(d, k.r) / f, k.cy - k.F * dot(d, k.u) / f, .62f, 0, SBR[i] / N, (C3){.8f, .9f, 1.f}); }
        if (wf < 1) for (int c = 0; c < Cc.nc; c++) if (cellv(&k, &Cc.c[c], rh)) for (int i = Cc.c[c].s, e = i + Cc.c[c].n; i < e; i++) { float *q = Cc.p[i]; V3 p = v3(q[0], q[1], q[2]); if (dot(p, k.c) < 1.004f || !prj(&k, p, &x, &y, &z)) continue; float day = ss(-.10f, .5f, dot(p, SUN)), L = (.17f + .50f * day) * (1 - .92f * wf) * dn; spl(x, y, sqrtf(.30f + powf(.00115f * k.F / z, 2)), cocf(&k, z), L * w, cx((C3){.30f, .46f, .62f}, (C3){.62f, .78f, .80f}, day)); }
        if (wf > 0) for (int c = 0; c < Cf.nc; c++) if (cellv(&k, &Cf.c[c], rh)) for (int i = Cf.c[c].s, e = i + Cf.c[c].n; i < e; i++) { float *q = Cf.p[i]; V3 p = v3(q[0], q[1], q[2]); if (dot(p, k.c) < 1.0015f || !prj(&k, p, &x, &y, &z)) continue; float L = .21f, u = 0; for (int h = 0; h < nh; h++) if ((int)q[3] == hi[h].cid) { float d = ang(p, hi[h].c), v = cl((hi[h].R - d) / .02f) * hi[h].a; u = fmaxf(u, v); L += v * (.46f + 2.0f * expf(-powf((hi[h].R - d - .012f) / .014f, 2))); }
            spl(x, y, sqrtf(.13f + powf(.00048f * k.F / z, 2)), cocf(&k, z), L * wf * w, cx((C3){.42f, .55f, .66f}, (C3){1.f, .80f, .60f}, u)); }
        if (wl > 0) for (int l = 0; l < nline; l++) { Line *g = LN + l; Cell ce = {g->m, g->r, 0, 0}; if (!cellv(&k, &ce, rh)) continue; int kd = g->kind; float u = 0, R = 0; V3 hc = {0, 0, 0}; if (kd == 0) for (int h = 0; h < nh; h++) if (g->cid == hi[h].cid) u = hi[h].a, R = hi[h].R, hc = hi[h].c; if (kd == 3 && alt > .75f) continue;
            float L0 = (kd == 2 ? .20f : kd == 3 ? .070f : .27f) * wl * w; C3 c0 = kd == 2 ? (C3){.12f, .36f, .62f} : kd == 3 ? (C3){.95f, .52f, .20f} : (C3){.55f, .68f, .78f}; int ok = 0; x = y = 0;
            for (int i = 0; i < g->n; i++) { int v = dot(g->p[i], k.c) > 1.001f && prj(&k, g->p[i], &x2, &y2, &z2); if (v && ok) { if (u > 0) { float d = ang(g->p[i], hc), q = cl((R - d) / .02f) * u; if (q > 0) { seg(x, y, x2, y2, 1.15f, cocf(&k, z2), w * q * (1.35f + 5 * expf(-powf((R - d - .012f) / .014f, 2))), (C3){1, .90f, .80f}); } else seg(x, y, x2, y2, .75f, cocf(&k, z2), L0, c0); } else seg(x, y, x2, y2, .75f, cocf(&k, z2), L0, c0); } ok = v; x = x2; y = y2; } }
        for (int c = 0; c < Cl.nc; c++) if (cellv(&k, &Cl.c[c], rh)) for (int i = Cl.c[c].s, e = i + Cl.c[c].n; i < e; i++) { float *q = Cl.p[i]; V3 p = v3(q[0], q[1], q[2]); if (dot(p, k.c) < 1.001f || !prj(&k, p, &x, &y, &z)) continue; float ni = 1 - ss(-.16f, .16f, dot(p, SUN)); if (ni <= 0) continue; spl(x, y, sqrtf(.27f + powf(.00016f * k.F / z, 2)), cocf(&k, z), q[3] * ni * mx(.40f, 1.0f, ne) * w, (C3){1.f, .62f, .26f}); }
    }
}
static void ring3(const Cam *k, V3 c, float R, float r, float L, C3 col) { V3 e1 = nrm(cross(c, v3(0, 0, 1))), e2 = cross(c, e1); int ok = 0; float x = 0, y = 0, x2, y2, z2; for (int i = 0; i <= 90; i++) { float q = i * 2 * PI / 90; V3 p = nrm(add(c, add(mul(e1, R * cosf(q)), mul(e2, R * sinf(q))))); int v = dot(p, k->c) > 1.002f && prj(k, p, &x2, &y2, &z2); if (v && ok) seg(x, y, x2, y2, r, 0, L, col); ok = v; x = x2; y = y2; } }
static void arc(const Cam *k, V3 a, V3 b, float hu, float ht, float fade, float r, float w) {   // дуга с ярким наконечником
    float d = ang(a, b); int n = 120 + (int)(d * 300), ok = 0; float x = 0, y = 0, x2, y2, z2;
    for (int i = 0; i <= n; i++) { float q = (float)i / n; if (q > hu) break; V3 p = mul(slerp(a, b, q), 1.0006f + ht * powf(fmaxf(1e-6f, sinf(PI * q)), .9f)); int v = prj(k, p, &x2, &y2, &z2) && !hid(k, p); float hl = expf(-(hu - q) / .10f); if (v && ok) seg(x, y, x2, y2, r, 0, (.75f + 6.5f * hl) * fade * w, cx((C3){1, .10f, .07f}, (C3){1, .56f, .42f}, hl)); ok = v; x = x2; y = y2; }
}

// ---------- перелёт ----------
static Shot *CS; static float CT;                                                              // текущая сцена и её время
#define T_FLY0 .10f
#define T_FLY1 1.42f
#define T_OPEN 2.30f
#define T_OPEN1 2.70f
#define T_OUT 4.05f
static float flys(float t) { return s5(lin(T_FLY0, T_FLY1, t)); }
static void cam_hop(float t, Cam *k) {
    Topic *a = TP + CS->a, *b = TP + CS->b; float s = flys(t), om = ang(a->p, b->p), sg = (a->p.x * b->p.y - a->p.y * b->p.x) > 0 ? 1 : -1, bump = fmaxf(0, sinf(PI * s)), pk = logf(.30f + 1.25f * om) - .5f * (logf(a->D) + logf(b->D)); if (pk < .28f) pk = .28f;
    float D = expf(mx(logf(a->D), logf(b->D), s) + pk * powf(bump, 1.15f)) * (1 - .055f * lin(T_FLY1 - .2f, 3.f, t)) * (1 + .06f * (1 - lin(0, .5f, t))), tilt = mx(.66f, .24f, bump), hd = sg * mx(mx(.20f, -.16f, s), .34f, bump * .8f), px = W * (H > W ? .5f : mx(.735f, .5f, bump)), py = H * (H > W ? .40f : mx(.47f, .50f, bump));
    frame3(nrm(slerp(a->p, b->p, s)), D, tilt, hd, -sg * .13f * bump, px, py, mx(5.f, 1.5f, bump), k);
}
static void cam_far(float t, Cam *k) {                                                         // итог: от последней темы — на всю планету
    Topic *a = TP + CS->a; float s = s5(lin(.10f, 1.5f, t)); V3 far = geo(27, 40); float D = expf(mx(logf(a->D), logf(H > W ? 2.9f : 3.25f), s)); frame3(nrm(slerp(a->p, far, s)), D, .66f * (1 - s), .18f * (1 - s) - .10f * lin(1.2f, 3.f, t), 0, W * (H > W ? .5f : mx(.735f, .70f, s)), H * (H > W ? .40f : .5f), 4 * (1 - s), k);
}
static void cam_intro(float t, Cam *k) {
    float s = eo(lin(.05f, 1.75f, t), 3.4f), e = s5(lin(1.80f, 3.0f, t)), D = mx(mx(H > W ? 4.2f : 5.2f, H > W ? 2.95f : 3.05f, s), H > W ? 1.25f : .92f, e) - .02f * lin(3, 4.1f, t); frame3(geo(mx(-128, 33, s) + 2.5f * t, mx(6, 41, s)), D, 0, 0, .10f * (1 - s) - .04f * (1 - e), W / 2.f, H * mx(H > W ? .44f : .5f, H > W ? 1.02f : 1.70f, e), 0, k);
}
// ---------- готовая картинка: ореолы, виньетка, кривая, зерно ----------
static void post(int f) {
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

// ---------- кольцо: тема закрывается в точку на карте и открывается из неё ----------
static void iris(float x, float y, float r, float soft, float g, int inside_planet) {           // внутри круга — ведущий (al = 0), снаружи — сцена
    if (r <= 0) return; float ws = 5 + soft * 26;
    for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float d = hypotf(i + .5f - x, j + .5f - y), m = cl((d - r) / 3 + .5f); int o = j * W + i; al[o] = fminf(al[o], fmaxf(m, inside_planet ? soft : 0)); float e = (d - r) / ws, q = g * (expf(-e * e) + .22f * expf(-fabsf(d - r) / (ws * 4.5f))); rgl[o] += q; }
}
static void title(const Shot *s, float t) {
    float in = 1.12f, x0 = H > W ? 64 : 112; int n = s->nl; if (t < in) return; float lh = 0; for (int i = 0; i < n; i++) lh = fmaxf(lh, MK[s->ln[i]].base + 24.f);
    float z = mx(1, H > W ? .62f : .47f, s5(lin(T_OPEN - .04f, T_OPEN1 + .12f, t))), yb = H > W ? H - 470 : mx(H - 142, H - 196, 1 - (z - .47f) / .53f), y1 = yb - (n - 1) * lh * z, top = y1 - MK[s->ln[0]].base * z, out = ei(lin(T_OUT - .30f, T_OUT, t), 2.6f), sh = ss(in, in + .35f, t) * (1 - ss(T_OUT - .30f, T_OUT, t)), wd = 0; for (int i = 0; i < n; i++) wd = fmaxf(wd, MK[s->ln[i]].w * z);
    for (int j = 0; j < H; j++) { float v = ss(top - 230 * z, top + 50 * z, j) * .82f * sh * (1 - ss(yb + 12, yb + 64, j) * cl((1 - z) / .38f)); if (v <= 0) continue; for (int i = 0; i < W; i++) { float a = v * (1 - ss(x0 + wd * .72f, x0 + wd * 1.35f + 60, i)); if (a <= 0) continue; int o = j * W + i; float k = 1 - a; dsp[o * 3] = dsp[o * 3] * k + 8 * a; dsp[o * 3 + 1] = dsp[o * 3 + 1] * k + 9 * a; dsp[o * 3 + 2] = dsp[o * 3 + 2] * k + 13 * a; al[o] = 1 - (1 - al[o]) * k; } }
    float ba = eo(lin(in, in + .32f, t), 4), bx = x0 - 34, by0 = top - 2, by1 = yb + 4, bh = (by1 - by0) * ba; if (out < 1) for (int j = (int)by0; j < by0 + bh * (1 - out); j++) for (int i = 0; i < (z > .7f ? 9 : 7); i++) if (j >= 0 && j < H) { float *q = lay + (j * W + (int)bx + i) * 4; q[0] = RED.r; q[1] = RED.g; q[2] = RED.b; q[3] = 1; if (j < ly0) ly0 = j; if (j >= ly1) ly1 = j + 1; }
    float ne = eo(lin(in + .02f, in + .30f, t), 4), zn = mx(1, z, .55f); put(s->num, x0, top - 32 * zn + (1 - ne) * 26, zn, (C3){.80f, .81f, .80f}, ne * (1 - out), ALL);
    for (int i = 0; i < n; i++) { float y = y1 + i * lh * z, h0 = (MK[s->ln[i]].h + 20) * z; for (int q = 0; q < 4; q++) { float tt = t + q * SHUT / 4, e = eo(lin(in + .05f + i * .07f, in + .42f + i * .07f, tt), 4.2f), o = ei(lin(T_OUT - .34f + i * .03f, T_OUT - .04f + i * .03f, tt), 2.6f); put(s->ln[i], x0, y + (1 - e) * h0 - o * h0, z, WHITE, .25f, y - MK[s->ln[i]].base * z - 6, y + (MK[s->ln[i]].h - MK[s->ln[i]].base) * z + 6); } }
}
static void place(const Cam *k, const Topic *q, float a, float big) {                           // подпись города на стойке
    float x, y, z, x2, y2, z2, hh = .030f * q->D * a; if (a <= 0 || !prj(k, q->p, &x, &y, &z) || !prj(k, mul(q->p, 1 + hh * 1.9f), &x2, &y2, &z2)) return; seg(x, y, x2, y2, .9f, 0, .6f * a, (C3){.9f, .9f, .88f}); (void)big;
}
static void hopshot(const Shot *s, float t) {
    Topic *a = TP + s->a, *b = TP + s->b; int fin = s->type == 2; void (*cam)(float, Cam *) = fin ? cam_far : cam_hop; Cam k; cam(t + SHUT / 2, &k); CS = (Shot *)s; float alA = 1 - ss(.35f, .9f, t); Hi hi[2] = {{a->cid, a->p, 3, alA}, {b->cid, b->p, fin ? 0 : 2.6f * (a->sz > 9 ? 1 : 1) * b->sz * eo(lin(1.05f, 1.75f, t), 2.0f), 1}};
    if (a->cid == b->cid && !fin) { hi[0].a = 0; hi[1].R = 3; hi[1].a = mx(1, .55f, sinf(PI * lin(.2f, 1.2f, t))); } SUN = sunat(nrm(sub(k.c, mul(k.f, -k.focus))));
    world(cam, t, 1, hi, fin ? 1 : 2); float x, y, z; int N = t < 1.6f ? 6 : 3;
    for (int q = 0; q < N; q++) { float tt = t + (q + .5f) * SHUT / N, w = 1.f / N; cam(tt, &k);
        if (!fin) { float hu = s5(lin(T_FLY0 - .02f, T_FLY1 - .10f, tt)), om = ang(a->p, b->p), ht = .012f + .13f * om * (om > 1 ? .8f : 1); arc(&k, a->p, b->p, hu, ht, 1, 2.0f, w); V3 hp = mul(slerp(a->p, b->p, hu), 1.0006f + ht * powf(fmaxf(1e-6f, sinf(PI * hu)), .9f)); if (prj(&k, hp, &x, &y, &z) && !hid(&k, hp)) { float p = 1 + 2.4f * hit(tt, T_FLY1 - .10f, 5); spl(x, y, 5.5f, 0, 9 * w * p, (C3){1, .74f, .62f}); glow(x, y, 74 + 60 * (p - 1) / 2.4f, .85f * w, (C3){1, .15f, .10f}); }
            for (int r = 0; r < 2; r++) { float g = eo((tt - (T_FLY1 - .10f) - r * .42f) / .85f, 2.4f); if (g > 0 && g < 1) ring3(&k, b->p, b->D * (.02f + .10f * g), 1.4f, 3.2f * (1 - g) * w, (C3){1, .28f, .2f}); } }
        else for (int i = 0; i < ntp; i++) { float ti = .75f + i * .075f, u = tt - ti; if (u > 0 && dot(TP[i].p, k.c) > 1.01f && prj(&k, TP[i].p, &x, &y, &z)) { spl(x, y, 5.0f, 0, (4 + 14 * expf(-u * 7)) * w, (C3){1, .55f, .42f}); glow(x, y, 46 + 90 * expf(-u * 5), .8f * w, (C3){1, .16f, .10f}); float g = eo(u / .8f, 2.5f); if (g < 1) ring3(&k, TP[i].p, .02f + .10f * g, 1.0f, 2.4f * (1 - g) * w, (C3){1, .3f, .22f}); } if (i && u > 0) arc(&k, TP[i - 1].p, TP[i].p, eo(u / .5f, 2), .03f + .14f * ang(TP[i - 1].p, TP[i].p), .55f, 1.1f, w); } }
    cam(t + SHUT / 2, &k);
    post((int)(t * FPS) + s->a * 777); for (int i = 0; i < W * H; i++) al[i] = 1; memset(rgl, 0, sizeof rgl);
    if (!fin && t > 1.25f) { float ap = eo(lin(1.25f, 1.6f, t), 3), x2, y2, z2, xq, yq, zq; const Mask *m = &MK[b->label]; if (prj(&k, b->p, &x2, &y2, &z2) && prj(&k, slerp(a->p, b->p, .90f), &xq, &yq, &zq)) { int left = xq > x2; { float lx = left ? x2 - 44 - m->w : x2 + 44, cxl = lx + m->w / 2.f, cyl = y2 + 2, rx = m->w / 2.f + 46, ry = 58; for (int j = (int)fmaxf(0, cyl - ry); j < fminf(H, cyl + ry); j++) for (int i = (int)fmaxf(0, cxl - rx); i < fminf(W, cxl + rx); i++) { float dx = fmaxf(0, fabsf(i - cxl) - m->w / 2.f + 14) / 60, dy = (j - cyl) / ry, q = 1 - dx * dx - dy * dy; if (q <= 0) continue; float k = 1 - .72f * ap * q * q * (3 - 2 * q) * .9f; float *p = dsp + (j * W + i) * 3; p[0] *= k; p[1] *= k; p[2] *= k; } } put(b->label, left ? x2 - 44 - m->w - (1 - ap) * 20 : x2 + 44 + (1 - ap) * 20, y2 + (yq > y2 + 30 ? -8 : m->base / 2.f + 12), 1, WHITE, ap, ALL); flushl(); } }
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
    if (fade > 0) { world(cam_intro, t, fade, 0, 0); for (int q = 0; q < 4; q++) { float tt = t + (q + .5f) * SHUT / 4, w = .25f * pf; if (pf <= 0) break; cam_intro(tt, &k); float st = fminf(.17f, 1.15f / (ntp > 1 ? ntp - 1 : 1)); for (int i = 0; i < ntp; i++) { float ti = .52f + i * st, v = tt - ti; if (v < 0) continue; if (i) arc(&k, TP[i - 1].p, TP[i].p, eo(v / .30f, 1.6f), .03f + .15f * ang(TP[i - 1].p, TP[i].p), 1, 1.35f, w); V3 p = TP[i].p; if (dot(p, k.c) > 1.01f && prj(&k, p, &x, &y, &z)) { spl(x, y, 5.2f, 0, (4 + 16 * expf(-v * 8)) * w, (C3){1, .60f, .46f}); glow(x, y, 44 + 110 * expf(-v * 6), .9f * w, (C3){1, .16f, .10f}); float g = eo(v / .7f, 2.5f); if (g < 1) ring3(&k, p, .02f + .11f * g, 1.1f, 2.6f * (1 - g) * w, (C3){1, .3f, .22f}); } } } }
    else for (int i = 0; i < W * H * 3; i += 3) acc[i] = .0036f, acc[i + 1] = .0043f, acc[i + 2] = .0062f;
    if (t > T_LIFT) { float gx = W / 2.f, gy = H * (H > W ? .44f : .5f), gg = ss(T_LIFT, T_LIFT + .6f, t); for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float dx = (i - gx) / W, dy = (j - gy) / W, g = expf(-(dx * dx * 5 + dy * dy * 9)) * gg; float *p = acc + (j * W + i) * 3; p[0] += .0075f * g; p[1] += .0085f * g; p[2] += .0125f * g; }
        psim(u); for (int i = 0; i < NP; i++) PA[i].q = PA[i].p; psim(u + SHUT * TS); int N = u < 1.8f ? 5 : 2; float w = 1.f / N, pa = 1 - ss(1.92f, 2.3f, u), px = W / 2.f, py = H * (H > W ? .44f : .5f);
        if (pa > 0) for (int q = 0; q < N; q++) { float f = (q + .5f) / N; for (int i = 0; i < NP; i++) { Part *p = PA + i; V3 v = add(mul(p->q, 1 - f), mul(p->p, f)); float zz = 33 - v.z; if (zz < 6) continue; float sc = 1500 / zz, g = ss(.6f + p->d, 1.3f + p->d, u), sp = sqrtf(dot(p->v, p->v)), co = 34 * fabsf(1 - 33 / zz), L = (.20f + .014f * fminf(sp, 30) + .12f * g) * w * pa * (mx(.7f, 1, ss(0, .28f, u)) + .9f * expf(-u * 9)); C3 c = cx(cx(p->c, (C3){1, .44f, .16f}, cl(sp * .02f) * (1 - g)), (C3){1.05f, .99f, .92f}, g); if (co > 26) co = 26; if (co > 3.5f) { if ((i + q) % 4) continue; L *= 4; } spl(px + v.x * sc, py - v.y * sc, .80f * p->sz * 33 / zz, co, L * 1.25f, c); } } }
    float f2 = 1 + .8f * hit(t, T_LIFT, 12); if (f2 > 1.01f) for (int i = 0; i < W * H * 3; i++) acc[i] *= f2;
    post((int)(t * FPS)); for (int i = 0; i < W * H; i++) al[i] = 1; memset(rgl, 0, sizeof rgl);
    float so = ss(1.78f, 2.02f, u); if (so > 0) { for (int l = 0; l < nlogo; l++) put(mLogo[l], LX[l], LY[l], 1, WHITE, so, ALL); float xs = mx(-300, W + 400, lin(1.95f, 2.95f, u)); for (int j = ly0; j < ly1; j++) for (int i = 0; i < W; i++) { float *q = lay + (j * W + i) * 4; if (q[3] <= 0) continue; float d = (i - xs + (j - H / 2) * .35f) / 70, g = expf(-d * d); q[0] = mx(q[0], q[3] * 1.05f, g); q[1] = mx(q[1], q[3] * 1.05f, g); q[2] = mx(q[2], q[3] * 1.02f, g); } flushl(); }
    static const C3 BC[3] = {{.239f, .745f, .431f}, {.949f, .663f, .231f}, {.604f, .627f, .659f}}; float by = LY[nlogo - 1] + 46, bx = nlogo > 1 ? LX[0] + 4 : W / 2.f - 189;       // три полосы канала: по одной на слог и на ноту
    for (int i = 0; i < 3; i++) { float a = eo(lin(2.74f + i * .13f, 2.96f + i * .13f, t), 3); if (a > 0) for (int j = (int)by; j < by + 15; j++) for (int q = 0; q < 112 * a; q++) { float ex = fmaxf(0, fmaxf(7.5f - q - .5f, q + .5f - (112 * a - 7.5f))), ey = j + .5f - by - 7.5f, v = cl(8 - sqrtf(ex * ex + ey * ey)); float *o = lay + (j * W + (int)bx + i * 133 + q) * 4; o[0] = BC[i].r * v; o[1] = BC[i].g * v; o[2] = BC[i].b * v; o[3] = v; if (j < ly0) ly0 = j; if (j >= ly1) ly1 = j + 1; } }
    float a2 = eo(lin(2.98f, 3.34f, t), 4); put(mSub, nlogo > 1 ? LX[0] + 4 : (W - MK[mSub].w) / 2.f, by + 88 + (1 - a2) * 22, 1, (C3){.82f, .82f, .81f}, a2, ALL); flushl();
    float far = hypotf(W, H) * .52f; if (t < .46f) { cam_intro(t, &k); float R = k.F / sqrtf(dot(k.c, k.c) - 1), v = eo(lin(0, .42f, t), 2.4f); float mm = ss(.16f, .44f, t); for (int i = 0; i < W * H; i++) al[i] = 1; float r = mx(far * 1.05f, R + 4, v); for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float d = hypotf(i + .5f - k.cx, j + .5f - k.cy), m = cl((d - r) / 3 + .5f); int o = j * W + i; al[o] = fmaxf(m, mm); float e = (d - r) / (5 + 26 * (1 - v)); rgl[o] += (expf(-e * e) + .2f * expf(-fabsf(d - r) / 60)) * ss(0, .1f, t) * (1 - ss(.30f, .46f, t)); } }
    if (t > T_IOPEN) { float v = ei(lin(T_IOPEN, T_IOPEN1, t), 1.9f); iris(W / 2.f, H * (H > W ? .44f : .5f), far * 1.05f * v, v, 1 - ss(.75f, 1, v), 0); }
    for (int i = 0; i < W * H; i++) { float m = al[i]; dsp[i * 3] *= m; dsp[i * 3 + 1] *= m; dsp[i * 3 + 2] *= m; if (rgl[i] > .003f) { float g = rgl[i] * 2.5f; dsp[i * 3] += 255 * (1 - expf(-1.9f * g)); dsp[i * 3 + 1] += 255 * (1 - expf(-1.9f * g * .22f)); dsp[i * 3 + 2] += 255 * (1 - expf(-1.9f * g * .15f)); } }
}
static float slen(const Shot *s) { return s->type == 0 ? T_IOPEN1 : T_OUT + .02f; }

// ---------- запуск ----------
static void rc(const char *fn, Cloud *q) { FILE *f = fopen(fn, "rb"); if (!f || fread(&q->n, 4, 1, f) != 1 || fread(&q->nc, 4, 1, f) != 1) { perror(fn); exit(1); } q->c = malloc(q->nc * sizeof(Cell)); q->p = malloc((size_t)q->n * 16); if (fread(q->c, sizeof(Cell), q->nc, f) != (size_t)q->nc || fread(q->p, 16, q->n, f) != (size_t)q->n) exit(1); fclose(f); }
int main(int ac, char **av) {
    const char *J = getenv("JOB") ? getenv("JOB") : "job"; char fn[300]; snprintf(fn, 300, "%s/masks.bin", J); FILE *f = fopen(fn, "rb"); if (!f || fread(&nmask, 4, 1, f) != 1) return 1; MK = calloc(nmask, sizeof(Mask));
    for (int i = 0; i < nmask; i++) { int q[3]; if (fread(q, 4, 3, f) != 3) return 1; Mask *m = MK + i; m->w = m->mw[0] = q[0]; m->h = m->mh[0] = q[1]; m->base = q[2]; m->mp[0] = malloc((size_t)q[0] * q[1]); if (!fread(m->mp[0], (size_t)q[0] * q[1], 1, f)) return 1; m->nm = 1; for (int l = 1; l < 7 && m->mw[l - 1] > 8 && m->mh[l - 1] > 8; l++) { int w = m->mw[l - 1] / 2, h = m->mh[l - 1] / 2, sw = m->mw[l - 1]; const uint8_t *s = m->mp[l - 1]; m->mw[l] = w; m->mh[l] = h; m->mp[l] = malloc((size_t)w * h); for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) m->mp[l][y * w + x] = (s[y * 2 * sw + x * 2] + s[y * 2 * sw + x * 2 + 1] + s[(y * 2 + 1) * sw + x * 2] + s[(y * 2 + 1) * sw + x * 2 + 1] + 2) / 4; m->nm++; } } fclose(f);
    rc("bin/coarse.bin", &Cc); rc("bin/fine.bin", &Cf); rc("bin/lights.bin", &Cl);
    f = fopen("bin/lines.bin", "rb"); if (!f || fread(&nline, 4, 1, f) != 1) return 1; LN = malloc(nline * sizeof(Line)); for (int i = 0; i < nline; i++) { Line *l = LN + i; int q[3]; if (fread(q, 4, 3, f) != 3 || fread(&l->m, 16, 1, f) != 1) return 1; l->kind = q[0]; l->cid = q[1]; l->n = q[2]; l->p = malloc(l->n * 12); if (fread(l->p, 12, l->n, f) != (size_t)l->n) return 1; } fclose(f);
    snprintf(fn, 300, "%s/job.txt", J); f = fopen(fn, "r"); if (!f) return 1; char w[32]; while (fscanf(f, "%31s", w) == 1) { int e = 1;
        if (!strcmp(w, "total")) e = fscanf(f, "%f", &total); else if (!strcmp(w, "speed")) e = fscanf(f, "%f", &SPD); else if (!strcmp(w, "rgba")) e = fscanf(f, "%d", &rgba); else if (!strcmp(w, "logo")) { e = fscanf(f, "%d", &nlogo); for (int i = 0; i < nlogo; i++) e = fscanf(f, "%d%f%f", &mLogo[i], &LX[i], &LY[i]); } else if (!strcmp(w, "sub")) e = fscanf(f, "%d", &mSub);
        else if (!strcmp(w, "topic")) { Topic *p = TP + ntp++; float lo, la; e = fscanf(f, "%f%f%d%d%f%f", &lo, &la, &p->cid, &p->label, &p->D, &p->sz); p->p = geo(lo, la); }
        else if (!strcmp(w, "shot")) { Shot *s = SH + nsh++; e = fscanf(f, "%f%d%d%d%d%d", &s->t0, &s->type, &s->a, &s->b, &s->num, &s->nl); for (int i = 0; i < s->nl; i++) e = fscanf(f, "%d", &s->ln[i]); }
        else if (!strcmp(w, "say")) { Sub *s = SB_ + nsb++; e = fscanf(f, "%f%f%d", &s->t0, &s->t1, &s->m); } if (e < 1) return 1; } fclose(f);
    if (!rgba) { snprintf(fn, 300, "%s/host.rgb", J); f = fopen(fn, "rb"); host = malloc(W * H * 3); if (!f || fread(host, W * H * 3, 1, f) != 1) return 1; fclose(f); }
    for (int i = 0; i < 2600; i++) { STAR[i] = nrm(v3(gau(), gau(), gau())); SBR[i] = .10f + 1.5f * powf(rnd(), 7); }
    int a = ac > 1 ? atoi(av[1]) : 0, b = ac > 2 ? atoi(av[2]) : (int)(total * FPS + .5f), st = ac > 3 ? atoi(av[3]) : 1; uint8_t *o = malloc(W * H * 4);
    for (int i = a; i < b; i += st) { float T = i / (float)FPS; const Shot *s = 0; for (int q = 0; q < nsh; q++) if (T >= SH[q].t0 - 1e-4f && T < SH[q].t0 + slen(SH + q) / SPD) s = SH + q;
        if (s) { memset(acc, 0, sizeof acc); CS = (Shot *)s; CT = (T - s->t0) * SPD; if (s->type == 0) intro(s, CT); else hopshot(s, CT); } else { memset(al, 0, sizeof al); memset(dsp, 0, sizeof dsp); }
        if (rgba) { for (int q = 0; q < W * H; q++) { for (int c = 0; c < 3; c++) { float v = dsp[q * 3 + c] + .5f; o[q * 4 + c] = v < 0 ? 0 : v > 255 ? 255 : (uint8_t)v; } o[q * 4 + 3] = (uint8_t)(cl(al[q]) * 255 + .5f); } if (fwrite(o, W * H * 4, 1, stdout) != 1) return 1; continue; }
        // проба: под переходом — условный ведущий со словами
        float zm = 1 + .012f * sinf(T * .9f); static float hb[W * H * 3]; for (int j = 0; j < H; j++) for (int q = 0; q < W; q++) { float x = (q - W / 2.f) / zm + W / 2.f, y = (j - H * .6f) / zm + H * .6f; int xi = x < 0 ? 0 : x > W - 2 ? W - 2 : (int)x, yi = y < 0 ? 0 : y > H - 2 ? H - 2 : (int)y; float fx = cl(x - xi), fy = cl(y - yi); for (int c = 0; c < 3; c++) { const uint8_t *p = host + (yi * W + xi) * 3 + c; hb[(j * W + q) * 3 + c] = (p[0] * (1 - fx) + p[3] * fx) * (1 - fy) + (p[W * 3] * (1 - fx) + p[W * 3 + 3] * fx) * fy; } }
        static float dk[W * H * 3], ak[W * H]; memcpy(dk, dsp, sizeof dk); memcpy(ak, al, sizeof ak); memcpy(dsp, hb, sizeof dsp); for (int q = 0; q < nsb; q++) if (T >= SB_[q].t0 && T < SB_[q].t1) { const Mask *m = &MK[SB_[q].m]; put(SB_[q].m, (W - m->w) / 2.f + 2, H - (H > W ? 300 : 96) + 3, 1, (C3){0, 0, 0}, .7f, ALL); flushl(); put(SB_[q].m, (W - m->w) / 2.f, H - (H > W ? 300 : 96), 1, WHITE, 1, ALL); } flushl();
        for (int q = 0; q < W * H; q++) for (int c = 0; c < 3; c++) { float v = dsp[q * 3 + c] * (1 - ak[q]) + dk[q * 3 + c] + .5f; o[q * 3 + c] = v < 0 ? 0 : v > 255 ? 255 : (uint8_t)v; }
        if (fwrite(o, W * H * 3, 1, stdout) != 1) return 1; }
    return 0;
}
