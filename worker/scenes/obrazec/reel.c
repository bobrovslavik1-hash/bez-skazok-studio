// reel.c — программа, которая рисует этот ролик целиком: 480 кадров, 1080×1920, ни одной камеры.
// Свет складывается в кадре с большим запасом яркости (HDR), смаз движения — несколько мгновений внутри одного кадра.
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include <stdint.h>
#include "assets.h"

enum { W = 1080, H = 1920, FPS = 30, NP = 160000 };
#define PI 3.14159265f
#define SHUT (.5f / FPS)
typedef struct { float x, y, z; } V3;
typedef struct { float r, g, b; } C3;
typedef struct { int w, h, base, nm, mw[7], mh[7]; uint8_t *mp[7]; } Mask;
typedef struct { V3 c, r, u, f; float F, cx, cy, focus, ap; } Cam;

static float acc[H * W * 3], tmp[H * W * 3], lay[H * W * 4], hol[H * W];
static int ly0 = H, ly1 = 0;
static Mask MK[NMASK];
static float land[NLAND][4], near_[NNEAR][4], light[NLIGHT][4];
static uint8_t *code[4];
static int nline, *ln, *lk; static V3 **lp; static float **la;
static const C3 WHITE = {.90f, .875f, .82f}, RED = {.783f, .041f, .036f}, GREY = {.30f, .33f, .37f}, GREEN = {.047f, .515f, .156f}, AMBER = {.888f, .397f, .044f};

// ---------- математика ----------
static inline float cl(float x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
static inline float lin(float a, float b, float x) { return cl((x - a) / (b - a)); }
static inline float ss(float a, float b, float x) { x = lin(a, b, x); return x * x * (3 - 2 * x); }
static inline float mx(float a, float b, float t) { return a + (b - a) * t; }
static inline float eo(float x, float p) { return 1 - powf(1 - cl(x), p); }
static inline float ei(float x, float p) { return powf(cl(x), p); }
static inline float eio(float x) { x = cl(x); return x < .5f ? 4 * x * x * x : 1 - powf(2 - 2 * x, 3) / 2; }
static inline float hit(float t, float t0, float k) { return t < t0 ? 0 : expf(-(t - t0) * k); }
static inline V3 v3(float x, float y, float z) { return (V3){x, y, z}; }
static inline V3 add(V3 a, V3 b) { return v3(a.x + b.x, a.y + b.y, a.z + b.z); }
static inline V3 sub(V3 a, V3 b) { return v3(a.x - b.x, a.y - b.y, a.z - b.z); }
static inline V3 mul(V3 a, float s) { return v3(a.x * s, a.y * s, a.z * s); }
static inline float dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline V3 cross(V3 a, V3 b) { return v3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x); }
static inline V3 nrm(V3 a) { return mul(a, 1 / sqrtf(dot(a, a) + 1e-20f)); }
static inline C3 cm(C3 a, float s) { return (C3){a.r * s, a.g * s, a.b * s}; }
static inline C3 cx(C3 a, C3 b, float t) { return (C3){mx(a.r, b.r, t), mx(a.g, b.g, t), mx(a.b, b.b, t)}; }
static uint32_t sd = 2463534242u;
static inline float rnd(void) { sd ^= sd << 13; sd ^= sd >> 17; sd ^= sd << 5; return (sd >> 8) / 16777216.f; }
static inline float gau(void) { return sqrtf(-2 * logf(rnd() + 1e-7f)) * cosf(2 * PI * rnd()); }
static V3 geo(float lon, float lat) { lon *= PI / 180; lat *= PI / 180; return v3(cosf(lat) * cosf(lon), cosf(lat) * sinf(lon), sinf(lat)); }
static V3 slerp(V3 a, V3 b, float t) { float w = acosf(fmaxf(-1, fminf(1, dot(a, b)))), s = sinf(w); if (s < 1e-5f) return a; return add(mul(a, sinf((1 - t) * w) / s), mul(b, sinf(t * w) / s)); }

// ---------- свет: точка с расфокусом, линия ----------
static inline void spl(float x, float y, float r0, float coc, float L, C3 c) {
    float r = sqrtf(r0 * r0 + coc * coc), a = r > .75f ? r - .75f : 0, b = r + .75f;
    if (x < -b || y < -b || x > W + b || y > H + b || L <= 0) return;
    float ab = 1 / (b - a), fl = a * a + 2 * ab * (b * b * b / 6 - (b * a * a / 2 - a * a * a / 3));
    L *= r0 * r0 / fl;
    int x0 = (int)ceilf(x - b - .5f), x1 = (int)floorf(x + b - .5f), y0 = (int)ceilf(y - b - .5f), y1 = (int)floorf(y + b - .5f);
    if (x0 < 0) x0 = 0; if (y0 < 0) y0 = 0; if (x1 >= W) x1 = W - 1; if (y1 >= H) y1 = H - 1;
    for (int j = y0; j <= y1; j++) {
        float dy = j + .5f - y; float *p = acc + (j * W + x0) * 3;
        for (int i = x0; i <= x1; i++, p += 3) {
            float dx = i + .5f - x, w = (b - sqrtf(dx * dx + dy * dy)) * ab;
            if (w <= 0) continue; if (w > 1) w = 1; w *= L;
            p[0] += w * c.r; p[1] += w * c.g; p[2] += w * c.b;
        }
    }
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
static inline int prj(const Cam *k, V3 p, float *x, float *y, float *d) {
    V3 v = sub(p, k->c); float z = dot(v, k->f); if (z < .004f) return 0;
    float s = k->F / z; *x = k->cx + dot(v, k->r) * s; *y = k->cy - dot(v, k->u) * s; *d = z; return 1;
}
static inline float cocf(const Cam *k, float z) { return k->ap * fabsf(1 - k->focus / z); }

// ---------- буквы ----------
static inline float smp(const Mask *m, int l, float x, float y) {
    const uint8_t *p = m->mp[l]; int w = m->mw[l], h = m->mh[l]; float k = 1.f / (1 << l); x = x * k - .5f; y = y * k - .5f;
    int i = (int)floorf(x), j = (int)floorf(y); if (i < -1 || j < -1 || i >= w || j >= h) return 0;
    float fx = x - i, fy = y - j;
#define P(a, b) ((a) < 0 || (b) < 0 || (a) >= w || (b) >= h ? 0.f : (float)p[(b) * w + (a)])
    return ((P(i, j) * (1 - fx) + P(i + 1, j) * fx) * (1 - fy) + (P(i, j + 1) * (1 - fx) + P(i + 1, j + 1) * fx) * fy) / 255.f;
}
static inline int lvl(const Mask *m, float s) { int l = 0; while (s < .62f && l < m->nm - 1) s *= 2, l++; return l; }
static void put(int id, float x, float y, float s, C3 c, float a, float c0, float c1) {     // x — левый край, y — базовая линия, c0..c1 — окно по высоте
    const Mask *m = &MK[id]; if (a <= .001f) return;
    float top = y - m->base * s; int l = lvl(m, s);
    int x0 = (int)fmaxf(0, floorf(x)), x1 = (int)fminf(W - 1, ceilf(x + m->w * s)), y0 = (int)fmaxf(fmaxf(0, c0 - 1), floorf(top)), y1 = (int)fminf(fminf(H - 1, c1 + 1), ceilf(top + m->h * s));
    if (y1 < y0 || x1 < x0) return; if (y0 < ly0) ly0 = y0; if (y1 >= ly1) ly1 = y1 + 1;
    for (int j = y0; j <= y1; j++) {
        float v = (j + .5f - top) / s, k = a * cl(j + 1 - c0) * cl(c1 - j); float *q = lay + (j * W + x0) * 4;
        for (int i = x0; i <= x1; i++, q += 4) { float w = smp(m, l, (i + .5f - x) / s, v) * k; if (w > 0) { q[0] += c.r * w; q[1] += c.g * w; q[2] += c.b * w; q[3] += w; } }
    }
}
#define ALL -9, H + 9
static void flushl(void) {
    for (int i = ly0 * W; i < ly1 * W; i++) { float *q = lay + i * 4, *p = acc + i * 3, k = 1 - fminf(1, q[3]); p[0] = p[0] * k + q[0]; p[1] = p[1] * k + q[1]; p[2] = p[2] * k + q[2]; }
    if (ly1 > ly0) memset(lay + ly0 * W * 4, 0, (size_t)(ly1 - ly0) * W * 16);
    ly0 = H; ly1 = 0;
}
static float number(int v, float x, float y, float s, C3 c, float a, int minw) {            // цифры одной ширины; возвращает правый край
    char b[16]; int n = snprintf(b, 16, "%d", v); float adv = DCELL * s;
    for (int i = 0; i < minw - n; i++) x += adv + ((minw - i) % 3 == 1 ? adv * .3f : 0);
    for (int i = 0; i < n; i++) { put(M_D0 + b[i] - '0', x - 4 * s, y, s, c, a, ALL); x += adv; if ((n - i) % 3 == 1 && i < n - 1) x += adv * .3f; }
    return x;
}
static void shade(float y0, float y1, float a) {                                            // мягкая тень под подписями
    for (int j = 0; j < H; j++) { float k = 1 - a * ss(y0, y1, j); if (k > .999f) continue; float *p = acc + j * W * 3; for (int i = 0; i < W * 3; i++) p[i] *= k; }
}
static void caption(int i, float t0, float t1, float t) {                                   // номер, слово, пояснение: въезжают и уезжают в своё окно
    float in = eo(lin(t0, t0 + .38f, t), 4), out = ei(lin(t1 - .22f, t1, t), 3); if (t < t0 || t > t1) return;
    float dy = (1 - in) * 170 - out * 170, a = 1 - out;
    put(M_N1 + i, 62, 1536 + dy * .25f, 1, cm(RED, 1.25f), in * a, ALL);
    for (int s = 0; s < 4; s++) { float tt = t + s * SHUT / 4, d = (1 - eo(lin(t0, t0 + .38f, tt), 4)) * 170 - ei(lin(t1 - .22f, t1, tt), 3) * 170; put(M_C1 + i, 58, 1690 + d, 1, WHITE, .25f, 1556, 1724); }
    float in2 = eo(lin(t0 + .12f, t0 + .55f, t), 4); put(M_S1 + i, 62, 1758, 1, (C3){.46f, .47f, .47f}, in2 * a, 1758 - 44 * in2, 1790);
}

// ---------- планета ----------
static V3 KYIV, BRUS, SUN, ENDS[7], STAR[2800]; static float SB[2800];
static float headp(float t) { return eio(lin(6.55f, 8.72f, t)); }
static Cam camw(float t) {
    float q = eo(lin(2.4f, 4.5f, t), 3.2f), w = eio(lin(2.5f, 5.35f, t)), e = eio(lin(5.15f, 6.95f, t)), s = headp(t);
    V3 a = geo(mx(-66, 23, w), mx(14, 43, w)), path = slerp(KYIV, BRUS, mx(.035f, 1.0f, s)), T = nrm(slerp(a, path, ss(0, .82f, e)));
    float D = expf(mx(mx(logf(17), logf(2.32f), q), logf(.225f), e)) * (1 + .10f * ss(8.3f, 9.2f, t)), tilt = 61 * PI / 180 * ss(.25f, 1, e);
    V3 up = T, no = nrm(sub(v3(0, 0, 1), mul(T, T.z))), ea = cross(no, up);
    V3 to = nrm(sub(BRUS, mul(T, dot(BRUS, T)))); float hd = atan2f(dot(to, ea), dot(to, no)); if (s > .82f) { V3 T2 = slerp(KYIV, BRUS, .82f), n2 = nrm(sub(v3(0, 0, 1), mul(T2, T2.z))), e2 = cross(n2, T2), o2 = nrm(sub(BRUS, mul(T2, dot(BRUS, T2)))); hd = atan2f(dot(o2, e2), dot(o2, n2)); }
    hd = hd * ss(.12f, .95f, e) + .16f * ss(7.0f, 9.2f, t);
    V3 dir = add(mul(no, cosf(hd)), mul(ea, sinf(hd)));
    Cam k; k.c = add(T, mul(add(mul(up, cosf(tilt)), mul(dir, -sinf(tilt))), D));
    k.f = nrm(sub(T, k.c)); k.r = cross(dir, up); k.u = cross(k.r, k.f);
    float rl = .035f * sinf(t * .9f) + .05f * e * sinf(t * 1.3f + 1); V3 r = add(mul(k.r, cosf(rl)), mul(k.u, sinf(rl))), u = sub(mul(k.u, cosf(rl)), mul(k.r, sinf(rl))); k.r = r; k.u = u;
    k.F = 1500; k.cx = 540 + 3 * sinf(t * 2.1f); k.cy = mx(850, 1010, e) + 3 * cosf(t * 1.7f); k.focus = D; k.ap = 7.5f * e; return k;
}
static void earth(const Cam *k) {
    float cc = dot(k->c, k->c) - 1;
    for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) {
        V3 d = nrm(add(add(k->f, mul(k->r, (i + .5f - k->cx) / k->F)), mul(k->u, (k->cy - j - .5f) / k->F)));
        float b = dot(k->c, d), ds = b * b - cc, cov = cl(.5f + ds * k->F / (2 * fmaxf(.02f, -b))); if (b > 0) cov = 0;
        float r = .0028f, g = .0036f, bl = .0052f;
        if (cov < 1 && b < 0) {
            V3 n = add(k->c, mul(d, -b)); float h = sqrtf(dot(n, n)), day = dot(n, SUN) / h; h = fmaxf(0, h - 1);
            float s = ss(-.42f, .42f, day), g1 = expf(-h / .010f) * 1.05f + expf(-h / .05f) * .17f, wr = expf(-powf((day + .06f) / .16f, 2));
            g1 *= .06f + 1.25f * s; r += g1 * mx(.16f, .95f, wr * .75f); g += g1 * mx(.42f, .46f, wr); bl += g1 * mx(.95f, .26f, wr * .85f);
        }
        if (cov > 0) {
            float q = sqrtf(fmaxf(0, ds)); V3 n = add(k->c, mul(d, -b - q)); float day = dot(n, SUN), cv = -dot(n, d), fr = powf(1 - cl(cv), 3.2f), s = ss(-.12f, .55f, day), s2 = ss(-.45f, .3f, day), wr = expf(-powf((day + .04f) / .13f, 2));
            float R = .0042f + .030f * s + fr * (.02f + .22f * s2 * mx(.3f, 2.2f, wr)), G = .0062f + .066f * s + fr * (.05f + .44f * s2), B = .0098f + .125f * s + fr * (.10f + .82f * s2 * mx(1, .45f, wr));
            r = mx(r, R, cov); g = mx(g, G, cov); bl = mx(bl, B, cov);
        }
        float *p = acc + (j * W + i) * 3; p[0] = r; p[1] = g; p[2] = bl;
    }
}
static int hid(const Cam *k, V3 p) { V3 d = sub(p, k->c); float a = dot(d, d), b = dot(k->c, d), c = dot(k->c, k->c) - 1, q = b * b - a * c; if (q <= 0) return 0; float t = (-b - sqrtf(q)) / a; return t > 0 && t < .9995f; }

static void world(float t) {                                                                // планета → города → граница → полёт по маршруту: один кадр без склеек
    Cam k = camw(t + SHUT / 2); earth(&k);
    float e = eio(lin(5.15f, 6.95f, t)), nb = ss(.35f, .85f, e), dn = fminf(1, powf(2.6f / (sqrtf(dot(k.c, k.c)) - 1), 1.1f)), dv = fabsf(logf(sqrtf(dot(camw(t + SHUT).c, camw(t + SHUT).c)) - .98f) - logf(sqrtf(dot(k.c, k.c)) - .98f));
    int N = dv > .02f || (t > 5.3f && t < 6.9f) ? 14 : 6; float w = 1.f / N, rr = .02f + .62f * eo(lin(6.0f, 7.6f, t), 2.2f);
    for (int s = 0; s < N; s++) {
        float tt = t + (s + .5f) * SHUT / N, x, y, z, x2, y2, z2; k = camw(tt);
        for (int i = 0; i < 2800; i++) { V3 d = STAR[i]; float f = dot(d, k.f); if (f < .1f) continue; float b = dot(k.c, d); if (b < 0 && b * b > dot(k.c, k.c) - 1) continue;
            spl(k.cx + k.F * dot(d, k.r) / f, k.cy - k.F * dot(d, k.u) / f, .62f, 0, SB[i] * w, (C3){.8f, .9f, 1.f}); }
        for (int i = 0; i < NLAND; i++) { V3 p = v3(land[i][0], land[i][1], land[i][2]); if (dot(p, k.c) < 1.004f) continue; if (!prj(&k, p, &x, &y, &z)) continue;
            float day = ss(-.10f, .5f, dot(p, SUN)), L = (.17f + .50f * day) * (land[i][3] > 0 ? 1 - nb : 1 - .6f * nb) * dn, r = sqrtf(.30f + powf(.00115f * k.F / z, 2));
            spl(x, y, r, cocf(&k, z), L * w, cx((C3){.30f, .46f, .62f}, (C3){.62f, .78f, .80f}, day)); }
        if (nb > 0) for (int i = 0; i < NNEAR; i++) { V3 p = v3(near_[i][0], near_[i][1], near_[i][2]); if (dot(p, k.c) < 1.0015f || !prj(&k, p, &x, &y, &z)) continue; int ua = near_[i][3] > 0;
            float r = sqrtf(.12f + powf(.00042f * k.F / z, 2)); spl(x, y, r, cocf(&k, z), nb * w * (ua ? .62f : .20f), ua ? (C3){.95f, .80f, .62f} : (C3){.42f, .55f, .66f}); }
        if (nb > 0) for (int l = 0; l < nline; l++) { int kd = lk[l]; C3 c = kd == 1 ? (C3){1, .93f, .84f} : kd == 2 ? (C3){.12f, .36f, .62f} : kd == 3 ? (C3){.95f, .52f, .20f} : (C3){.55f, .68f, .78f}; float L = (kd == 1 ? 1.15f : kd == 2 ? .30f : kd == 3 ? .13f : .42f) * nb * w, r = kd == 1 ? 1.05f : .75f; int ok = 0;
            for (int i = 0; i < ln[l]; i++) { int v = dot(lp[l][i], k.c) > 1.001f && prj(&k, lp[l][i], &x2, &y2, &z2);
                if (v && ok) seg(x, y, x2, y2, r, cocf(&k, z2), L * cl((rr - la[l][i]) / .03f) * (1 + 5 * expf(-powf((rr - la[l][i] - .015f) / .012f, 2)) * (t < 7.6f)), c); ok = v; x = x2; y = y2; z = z2; } }
        for (int i = 0; i < NLIGHT; i++) { V3 p = v3(light[i][0], light[i][1], light[i][2]); if (dot(p, k.c) < 1.001f || !prj(&k, p, &x, &y, &z)) continue;
            float ni = 1 - ss(-.16f, .16f, dot(p, SUN)); if (ni <= 0) continue; float r = sqrtf(.27f + powf(.00016f * k.F / z, 2));
            spl(x, y, r, cocf(&k, z), light[i][3] * ni * mx(.40f, 1.05f, nb) * w, (C3){1.f, .62f, .26f}); }
        // сигналы из Киева: дуги над планетой
        float af = 1 - ss(5.5f, 6.2f, t);
        for (int a = 0; a < 7 && af > 0; a++) { float ta = 3.72f + a * .19f, dst = acosf(dot(KYIV, ENDS[a])), dur = .55f + dst * .30f, u = (tt - ta) / dur; if (u < 0) continue; float hu = eio(u) * 1.0f; int n = 90 + (int)(dst * 260), ok = 0;
            for (int i = 0; i <= n; i++) { float q = (float)i / n; if (q > hu) break; V3 p = mul(slerp(KYIV, ENDS[a], q), 1 + (.06f + .17f * dst) * sinf(PI * q) * .9f); int v = prj(&k, p, &x2, &y2, &z2) && !hid(&k, p);
                float L = (.55f + 7.5f * expf(-(hu - q) / .085f) * (1 - ss(.0f, .5f, u - 1))) * af * w; if (v && ok) seg(x, y, x2, y2, 1.15f, 0, L, cx((C3){1, .16f, .11f}, (C3){1, .62f, .45f}, expf(-(hu - q) / .05f))); ok = v; x = x2; y = y2; }
            if (u > .93f && u < 2.6f) { float g = eo((u - .93f) / 1.2f, 3), R = .012f + .075f * g; V3 c = ENDS[a], e1 = nrm(cross(c, v3(0, 0, 1))), e2 = cross(c, e1); ok = 0;
                for (int i = 0; i <= 72; i++) { float q = i * 2 * PI / 72; V3 p = nrm(add(c, add(mul(e1, R * cosf(q)), mul(e2, R * sinf(q))))); int v = dot(p, k.c) > 1.002f && prj(&k, p, &x2, &y2, &z2); if (v && ok) seg(x, y, x2, y2, .9f, 0, 2.6f * (1 - g) * w, (C3){1, .30f, .22f}); ok = v; x = x2; y = y2; } } }
        if (t < 6.3f && t > 3.6f && dot(KYIV, k.c) > 1.01f && prj(&k, KYIV, &x, &y, &z)) { float pu = fmodf(tt * 2, 1); spl(x, y, 3.2f, 0, 6 * w * af, (C3){1, .45f, .32f}); glow(x, y, 20 + 70 * pu, .9f * (1 - pu) * w * af, (C3){1, .2f, .15f}); }
        // маршрут
        float hp = headp(tt), rv = ss(6.35f, 6.6f, t);
        if (rv > 0) { int n = 420, ok = 0, o2 = 0; float gx = 0, gy = 0;
            for (int i = 0; i <= n; i++) { float q = (float)i / n; V3 g0 = slerp(KYIV, BRUS, q), p = mul(g0, 1.0004f + .017f * powf(sinf(PI * q), .85f));
                if (dot(g0, k.c) > 1.0008f && prj(&k, g0, &x2, &y2, &z2)) { if (o2) seg(gx, gy, x2, y2, .7f, cocf(&k, z2), (q <= hp ? .34f : .085f) * rv * w, (C3){1, .55f, .45f}); o2 = 1; gx = x2; gy = y2; } else o2 = 0;
                if (q > hp) { ok = 0; continue; }
                int v = prj(&k, p, &x2, &y2, &z2) && !hid(&k, p); if (v && ok) { float hl = expf(-(hp - q) / .10f); seg(x, y, x2, y2, 1.9f, cocf(&k, z2) * .6f, (1.5f + 5 * hl) * rv * w, cx((C3){1, .085f, .06f}, (C3){1, .50f, .36f}, hl)); } ok = v; x = x2; y = y2; }
            V3 p = mul(slerp(KYIV, BRUS, hp), 1.0004f + .017f * powf(sinf(PI * hp) + 1e-6f, .85f)); if (prj(&k, p, &x, &y, &z)) { float pw = 1 + 2.2f * hit(tt, 8.72f, 5); spl(x, y, 5.5f, 0, 9 * w * rv * pw, (C3){1, .74f, .62f}); glow(x, y, 95 * pw, .95f * w * rv, (C3){1, .15f, .10f}); }
            for (int i = 1; i <= (int)(KMTOTAL / 100); i++) { float q = i * 100 / KMTOTAL; if (q > hp) break; V3 a = slerp(KYIV, BRUS, q), d = nrm(cross(a, BRUS)); if (prj(&k, nrm(add(a, mul(d, .0035f))), &x, &y, &z) && prj(&k, nrm(sub(a, mul(d, .0035f))), &x2, &y2, &z2)) seg(x, y, x2, y2, .8f, cocf(&k, z), .55f * rv * w, (C3){1, .6f, .5f}); }
            if (t > 8.72f) { float g = eo((tt - 8.72f) / .7f, 2.5f), R = .004f + .05f * g; V3 c = BRUS, e1 = nrm(cross(c, v3(0, 0, 1))), e2 = cross(c, e1); ok = 0; for (int i = 0; i <= 90; i++) { float q = i * 2 * PI / 90; V3 p3 = nrm(add(c, add(mul(e1, R * cosf(q)), mul(e2, R * sinf(q))))); int v = prj(&k, p3, &x2, &y2, &z2); if (v && ok) seg(x, y, x2, y2, 1.5f, 0, 3.f * (1 - g) * w, (C3){1, .28f, .2f}); ok = v; x = x2; y = y2; } } }
    }
    // города: подпись на стойке, стоит на земле
    static const float LL[6][3] = {{30.523f, 50.45f, 0}, {24.03f, 49.84f, .235f}, {21.01f, 52.23f, .40f}, {14.44f, 50.08f, .56f}, {13.40f, 52.52f, .66f}, {4.352f, 50.847f, .80f}};
    if (t > 6.2f) { k = camw(t + SHUT / 2); shade(1430, 1760, .82f); shade(-1, 0, 0); for (int j = 0; j < 700; j++) { float a = 1 - .55f * (1 - ss(330, 700, j)) * ss(6.2f, 6.8f, t); float *p = acc + j * W * 3; for (int i = 0; i < W * 3; i++) p[i] *= a; }
        for (int i = 0; i < 6; i++) { float x, y, z, x2, y2, z2; V3 g0 = geo(LL[i][0], LL[i][1]); float ap = i ? eo(lin(LL[i][2] - .16f, LL[i][2] + .03f, headp(t)), 3) : eo(lin(6.3f, 6.7f, t), 3); if (ap <= 0 || dot(g0, k.c) < 1.001f) continue;
            float hh = (i == 0 || i == 5 ? .017f : .011f) * ap; if (!prj(&k, g0, &x, &y, &z) || !prj(&k, mul(g0, 1 + hh), &x2, &y2, &z2)) continue; if (y > 1560 || y2 < 560) continue;
            float s = fminf(1.25f, fmaxf(.5f, .235f / z)), big = i == 0 || i == 5 ? 1.12f : .80f, a = ap * ss(1560, 1380, y) * ss(560, 660, y2); const Mask *m = &MK[M_L_KYIV + i];
            seg(x, y, x2, y2, .9f, 0, .55f * a, (C3){.9f, .9f, .88f}); spl(x, y, 4.2f, 0, 2.2f * a, i == 0 || i == 5 ? (C3){1, .30f, .22f} : (C3){.9f, .9f, .86f});
            float lx = x2 - m->w * s * big * (i ? .5f : 1.f) - (i ? 0 : 20 * s); lx = fminf(W - 36 - m->w * s * big, fmaxf(36, lx)); put(M_L_KYIV + i, lx, y2 - 12 * s, s * big, i == 0 || i == 5 ? WHITE : (C3){.52f, .54f, .55f}, a, ALL); }
        flushl();
        float hp = headp(t), a = ss(6.45f, 6.7f, t), up = (1 - eo(lin(6.45f, 6.85f, t), 4)) * 40; int km = (int)(KMTOTAL * hp + .5f);
        float xr = number(km, 58, 452 + up, 1 + .035f * hit(t, 8.72f, 9), t > 8.72f ? cx(WHITE, (C3){2.2f, .5f, .4f}, hit(t, 8.72f, 6)) : WHITE, a, 1); put(M_KM, xr + 22, 452 + up, 1, (C3){.52f, .53f, .53f}, a, ALL); put(M_ROUTE, 62, 530 + up, 1, (C3){.60f, .61f, .60f}, a, ALL); flushl();
    }
}

// ---------- титры ----------
static inline void tex(float u, float v, int l, float *o) { int w = CODEW >> l, h = CODEH >> l; u = u / (1 << l) - .5f; v = v / (1 << l) - .5f; int i = (int)floorf(u), j = (int)floorf(v); float fx = u - i, fy = v - j; if (i < 0 || i >= w - 1) { o[0] = o[1] = o[2] = 0; return; } j = ((j % h) + h) % h; int j2 = (j + 1) % h; const uint8_t *a = code[l] + (j * w + i) * 3, *b = code[l] + (j2 * w + i) * 3;
    for (int c = 0; c < 3; c++) o[c] = ((a[c] * (1 - fx) + a[c + 3] * fx) * (1 - fy) + (b[c] * (1 - fx) + b[c + 3] * fx) * fy) / 255.f; }
static void backdrop(float t) {                                                             // за буквами — наклонная стена из этого самого кода, не в фокусе
    float ph = .66f, cs = cosf(ph), sn = sinf(ph), ro = -.12f + .012f * t, cr = cosf(ro), sr = sinf(ro);
    for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) {
        float dx = (i - 540) / 1500.f, dy = (j - 960) / 1500.f, a = dx * cr - dy * sr, b = dx * sr + dy * cr, v = b * 1500 / (cs - b * sn), z = 1500 + v * sn, u = a * z, q = z / 1500, bl = fabsf(q - 1) * 2.6f; float o[3], *p = acc + (j * W + i) * 3;
        int l = bl > 1.3f ? 3 : bl > .75f ? 2 : 1; tex(u * .92f + 850, v * .92f + 900 + t * 150, l, o);
        float vg = expf(-(dx * dx * 5.5f + dy * dy * 3.2f)), k = .105f * vg; p[0] = .0050f + .010f * vg + o[0] * o[0] * k * .8f; p[1] = .0056f + .0095f * vg + o[1] * o[1] * k * .85f; p[2] = .0072f + .0105f * vg + o[2] * o[2] * k;
    }
}
static float Y1, Y2, YK, KS;                                                                    // базовые линии двух строк, масштаб слова «КОД»
static void kod(float t, float s, float px, float py, float wt, int hole) {                 // «КОД»: внутри букв бегут строки программы; просвет «О» — окно в следующую сцену
    const Mask *m = &MK[M_KOD], *g = &MK[M_HOLE]; int l = lvl(m, s), tl = s * 1.55f < .45f ? 2 : s * 1.55f < 1.0f ? 1 : 0;
    int x0 = (int)fmaxf(0, px - HOLEX * s), x1 = (int)fminf(W - 1, px + (m->w - HOLEX) * s), y0 = (int)fmaxf(0, py - HOLEY * s), y1 = (int)fminf(H - 1, py + (m->h - HOLEY) * s); if (y0 < ly0) ly0 = y0; if (y1 >= ly1) ly1 = y1 + 1;
    for (int j = y0; j <= y1; j++) for (int i = x0; i <= x1; i++) { float u = (i + .5f - px) / s + HOLEX, v = (j + .5f - py) / s + HOLEY, a = smp(m, l, u, v) * wt;
        if (hole) { float h = smp(g, l, u, v); if (h > 0) hol[j * W + i] += h * wt; }
        if (a <= 0) continue; float o[3]; tex(u * .56f + 30, v * .56f + t * 210, tl, o); float lum = fmaxf(o[0], fmaxf(o[1], o[2])), q = cl(lum * lum * 1.05f), *p = lay + (j * W + i) * 4, gr = .82f + .30f * v / m->h;
        p[0] += a * mx(RED.r * gr, .96f, q); p[1] += a * mx(RED.g * gr, .80f * mx(1, o[1] / (lum + .01f), .35f), q); p[2] += a * mx(RED.b * gr, .72f * mx(1, o[2] / (lum + .01f), .35f), q); p[3] += a; }
}
static void titles(float t) {
    int zoom = t > 2.38f; if (zoom) { world(t); memcpy(tmp, acc, sizeof acc); }
    backdrop(t); int N = zoom ? 10 : 8; float w = 1.f / N; memset(hol, 0, sizeof hol);
    const float R[3] = {.5f, 1.f, 1.5f}; float hS = MK[M_KAMERY].h, hN = MK[M_NET].h;
    for (int s = 0; s < N; s++) { float tt = t + (s + .5f) * SHUT / N, sh = 9 * (hit(tt, 0, 13) + 1.5f * hit(tt, 1.5f, 11)), jx = sh * sinf(tt * 91), jy = sh * cosf(tt * 77), z = 1 + .11f * hit(tt, 0, 14) * (tt < .5f) + .012f * tt;
#define SX(x) (540 + ((x) - 540) * z + jx)
#define SY(y) (930 + ((y) - 930) * z + jy)
        if (tt < 1.62f) { for (int i = 0; i < 3; i++) { float in = i ? eio(lin(R[i - 1] - .15f, R[i - 1] + .09f, tt)) : 1, out = eio(lin(R[i] - .15f, R[i] + .09f, tt)), d = (1 - in) * hS * 1.12f - out * hS * 1.12f; if (in <= 0 || out >= 1) continue; put(M_KAMERY + i, SX(60), SY(Y2 + d), z, WHITE, w, SY(Y2 - hS - 6), SY(Y2 + 14)); }
            float out = eio(lin(1.35f, 1.59f, tt)); put(M_NET, SX(58), SY(Y1 - out * hN * 1.12f), z, cm(RED, 1.12f), w, SY(Y1 - hN - 6), SY(Y1 + 14)); }
        if (tt > 1.35f) { float in = eio(lin(1.35f, 1.59f, tt)), zz = expf(3.62f * ei(lin(2.40f, 3.0f, tt), 2.3f)), zk = 1 + .42f * hit(tt, 1.5f, 19) + .035f * lin(1.5f, 2.5f, tt); float kx = 60 + HOLEX * KS, ky = YK + (HOLEY - MK[M_KOD].base) * KS, qx = mx(kx, 540, ei(lin(2.36f, 2.9f, tt), 1.6f)), qy = mx(ky, 850, ei(lin(2.36f, 2.9f, tt), 1.6f)); float al = tt > 1.5f ? 1 : 0;
            float tz = z * zz, tx = qx + (60 - kx) * tz + jx, ty = qy + (Y1 + (1 - in) * hN * 1.12f - ky) * tz + jy; if (zz < 6) put(M_TOLKO, tx, ty, tz, WHITE, w, zz > 1.02f ? -9 : SY(Y1 - hN - 6), zz > 1.02f ? H + 9 : SY(Y1 + 14));
            if (al > 0) kod(tt, KS * z * zz * zk, qx + jx, qy + jy, w, zoom); } }
    if (zoom) for (int i = 0; i < W * H; i++) { float h = fminf(1, hol[i]); if (t > 2.93f) h = fmaxf(h, ss(2.93f, 3.0f, t)); float *p = acc + i * 3, *q = tmp + i * 3; p[0] = mx(p[0], q[0], h); p[1] = mx(p[1], q[1], h); p[2] = mx(p[2], q[2], h); }
    shade(1430, 1700, .6f); flushl();
}

// ---------- цифры канала ----------
#define UN 16.f
static float CH[NCOL]; static int IMAX;
static Cam camd(float t) {
    float e = eio(lin(8.7f, 11.1f, t)), th = mx(-.92f, 0, e), D = mx(21, 33, e) - .55f * lin(11, 16, t) * 3, tx = mx(1.5f, 0, e), ty = mx(5.2f, 10.6f, e), cy = mx(4.2f, 10.9f, e); Cam k;
    k.c = v3(tx + D * sinf(th), cy, D * cosf(th)); k.f = nrm(sub(v3(tx, ty, 0), k.c)); k.r = nrm(cross(k.f, v3(0, 1, 0))); k.u = cross(k.r, k.f); k.F = 1500; k.cx = 540; k.cy = 900; k.focus = D; k.ap = mx(26, 7, e); return k;
}
static float grow(int i, float t) { return eo(lin(9.12f + .052f * i, 9.12f + .052f * i + .85f, t), 3.6f); }
static C3 colc(int i) { return i == IMAX ? (C3){1, .10f, .075f} : (C3){.62f, .72f, .80f}; }
static void floord(const Cam *k, float w, float a) { float x, y, z; for (int gz = -16; gz <= 14; gz++) for (int gx = -20; gx <= 20; gx++) if (prj(k, v3(gx, 0, gz), &x, &y, &z)) spl(x, y, 1.15f, cocf(k, z), .34f * w * a * expf(-(gx * gx + gz * gz) / 190.f), (C3){.55f, .68f, .8f}); }
static void void_(float t, float cyb) { for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float dx = (i - 540) / 1080.f, dy = (j - cyb) / 1080.f, g = expf(-(dx * dx * 2.6f + dy * dy * 1.7f)); float *p = acc + (j * W + i) * 3; p[0] = .0044f + .0085f * g; p[1] = .0050f + .0095f * g; p[2] = .0066f + .0135f * g; } }
static void data(float t) {
    void_(t, 980); int N = t < 10.9f ? 6 : 4; float w = 1.f / N;
    for (int s = 0; s < N; s++) { float tt = t + (s + .5f) * SHUT / N, x, y, z; Cam k = camd(tt); floord(&k, w, 1);
        for (int i = 0; i < NCOL; i++) { float g = grow(i, tt), h = CH[i] * g, bx = i - 9; int nl = (int)(h / .155f); C3 c = colc(i); float top = 1 - lin(.75f, 1, g);
            for (int l = 0; l <= nl; l++) { float yy = l * .155f, fr = fminf(1, (h - yy) / .155f), ed = expf(-(h - yy) / .55f); if (fr <= 0) continue;
                for (int q = 0; q < 16; q++) { float px = bx + ((q & 3) - 1.5f) * .175f, pz = ((q >> 2) - 1.5f) * .175f; float L = (i == IMAX ? .95f : .46f) * (.72f + .5f * yy / UN) * fr + ed * (1.0f + 5 * top) * (g < .999f || i == IMAX ? 1 : .55f); C3 cc = cx(c, (C3){1, .82f, .72f}, cl(ed * (.35f + top)));
                    if (prj(&k, v3(px, yy + .05f, pz), &x, &y, &z)) spl(x, y, .052f * k.F / z, cocf(&k, z), L * w, cc);
                    if (yy < 5 && prj(&k, v3(px, -yy - .05f, pz), &x, &y, &z)) spl(x, y, .052f * k.F / z, cocf(&k, z) + .8f + yy * 1.1f, L * .20f * expf(-yy * .55f) * w, cc); } } }
        float x2, y2, z2; if (prj(&k, v3(-9.6f, 0, .5f), &x, &y, &z) && prj(&k, v3(9.6f, 0, .5f), &x2, &y2, &z2)) seg(x, y, x2, y2, .8f, 0, .35f * w * ss(9.1f, 9.5f, t), (C3){.7f, .75f, .8f}); }
    Cam k = camd(t + SHUT / 2); float x, y, z, a = ss(10.75f, 11.1f, t); shade(1430, 1760, .85f);
    if (prj(&k, v3(-9, 0, .6f), &x, &y, &z)) put(M_DAY0, x - 34, y + 46, 1, (C3){.36f, .38f, .40f}, a, ALL); if (prj(&k, v3(9, 0, .6f), &x, &y, &z)) put(M_DAY1, x - 62, y + 46, 1, (C3){.36f, .38f, .40f}, a, ALL);
    float b = eo(lin(10.62f, 10.95f, t), 4); if (prj(&k, v3(IMAX - 9, CH[IMAX], 0), &x, &y, &z)) { put(M_TOP, x - MK[M_TOP].w - 34, y + 56, mx(.8f, 1, b), cm(RED, 1.35f), b, ALL); put(M_TOPD, x - MK[M_TOPD].w - 36, y + 106, 1, (C3){.52f, .53f, .53f}, b, ALL); }
    float q = eo(lin(9.2f, 10.75f, t), 2.6f), in = eo(lin(9.05f, 9.45f, t), 4); number((int)(VSUM * q + .5f), 58, 452 + (1 - in) * 40, 1, WHITE, in, 1); put(M_VIEWS, 62, 530 + (1 - in) * 40, 1, (C3){.66f, .67f, .66f}, in, ALL); put(M_YT, 62, 584, 1, (C3){.33f, .35f, .37f}, ss(9.5f, 9.9f, t), ALL); flushl();
}

// ---------- частицы: столбцы рассыпаются и собираются в название ----------
typedef struct { V3 p, q, v, T; float d, sz; C3 c; } Part;
static Part *PA; static V3 *FL; static float simt = -1;
enum { G = 32 };
static inline V3 field(V3 p) { p = add(p, v3(640, 640, 640)); int i = (int)p.x, j = (int)p.y, k = (int)p.z; float a = p.x - i, b = p.y - j, c = p.z - k; V3 o = {0, 0, 0}; for (int m = 0; m < 8; m++) { float w = (m & 1 ? a : 1 - a) * (m & 2 ? b : 1 - b) * (m & 4 ? c : 1 - c); V3 f = FL[(((k + (m >> 2)) & (G - 1)) * G + ((j + ((m >> 1) & 1)) & (G - 1))) * G + ((i + (m & 1)) & (G - 1))]; o = add(o, mul(f, w)); } return o; }
static int cmpx(const void *a, const void *b) { float x = *(const float *)a, y = *(const float *)b; return (x > y) - (x < y); }
#define TX 90.f
#define TB1 858.f
#define TB2 1076.f
#define S0 (1500.f / 33.f)
static V3 scr(float x, float y) { return v3((x - 540) / S0, 10.6f + (900 - y) / S0, 0); }
static void pinit(void) {
    sd = 99991; PA = calloc(NP, sizeof(Part)); FL = calloc(G * G * G, sizeof(V3)); V3 *A = calloc(G * G * G, sizeof(V3)), *B = calloc(G * G * G, sizeof(V3));
    for (int i = 0; i < G * G * G; i++) A[i] = v3(gau(), gau(), gau());
#define AT(M, x, y, z) M[((((z) + G) & (G - 1)) * G + (((y) + G) & (G - 1))) * G + (((x) + G) & (G - 1))]
    for (int r = 0; r < 3; r++) { for (int z = 0; z < G; z++) for (int y = 0; y < G; y++) for (int x = 0; x < G; x++) { V3 s = {0, 0, 0}; for (int d = -1; d < 2; d += 2) { s = add(s, AT(A, x + d, y, z)); s = add(s, AT(A, x, y + d, z)); s = add(s, AT(A, x, y, z + d)); } AT(B, x, y, z) = add(mul(AT(A, x, y, z), .25f), mul(s, .125f)); } V3 *q = A; A = B; B = q; }
    float mxx = 0; for (int z = 0; z < G; z++) for (int y = 0; y < G; y++) for (int x = 0; x < G; x++) { V3 dx = sub(AT(A, x + 1, y, z), AT(A, x - 1, y, z)), dy = sub(AT(A, x, y + 1, z), AT(A, x, y - 1, z)), dz = sub(AT(A, x, y, z + 1), AT(A, x, y, z - 1)); V3 c = v3(dy.z - dz.y, dz.x - dx.z, dx.y - dy.x); AT(FL, x, y, z) = c; mxx += dot(c, c); }
    mxx = 1 / sqrtf(mxx / (G * G * G)); for (int i = 0; i < G * G * G; i++) FL[i] = mul(FL[i], mxx);
    float (*ka)[2] = malloc(NP * 8), (*kb)[4] = malloc(NP * 16); V3 *P0 = malloc(NP * sizeof(V3)); C3 *C0 = malloc(NP * sizeof(C3)); float cs[NCOL + 1]; cs[0] = 0; for (int i = 0; i < NCOL; i++) cs[i + 1] = cs[i] + CH[i] + .25f;
    for (int i = 0; i < NP; i++) { float r = rnd() * cs[NCOL]; int c = 0; while (c < NCOL - 1 && r > cs[c + 1]) c++; int l = (int)(rnd() * (CH[c] / .155f + 1)); P0[i] = v3(c - 9 + ((int)(rnd() * 4) - 1.5f) * .175f + gau() * .02f, l * .155f + .05f + gau() * .02f, ((int)(rnd() * 4) - 1.5f) * .175f + gau() * .02f); C0[i] = colc(c); ka[i][0] = P0[i].x + gau() * 2.2f; ka[i][1] = i; }
    const Mask *m1 = &MK[M_BEZ], *m2 = &MK[M_SKAZOK];
    for (int i = 0; i < NP;) { const Mask *m = rnd() < .36f ? m1 : m2; float u = rnd() * m->w, v = rnd() * m->h; if (smp(m, 0, u, v) < .35f + .5f * rnd()) continue; kb[i][0] = u + (TX - 540); kb[i][1] = TX + u; kb[i][2] = (m == m1 ? TB1 : TB2) - m->base + v; kb[i][3] = 0; i++; }
    qsort(ka, NP, 8, cmpx); qsort(kb, NP, 16, cmpx);
    for (int i = 0; i < NP; i++) { int s = (int)ka[i][1]; Part *p = PA + i; p->p = p->q = P0[s]; p->c = C0[s]; p->T = scr(kb[i][1], kb[i][2]); p->d = .30f * (kb[i][1] / W) + .16f * rnd(); p->sz = .7f + .6f * rnd();
        float a = 2 * PI * rnd(), up = rnd(); float sk = rnd() < .10f ? 3.6f : 1; p->v = v3(cosf(a) * (3.f + 9 * rnd()) * sk, (2 + 13 * up * up) * sk, sinf(a) * (1.5f + 5 * rnd()) * sk); }
    free(ka); free(kb); free(P0); free(C0); free(A); free(B); simt = 12.f;
}
static void psim(float t) {
    if (!PA) pinit(); const float dt = 1.f / 120;
    while (simt < t - 1e-4f) { float u = simt - 12; for (int i = 0; i < NP; i++) { Part *p = PA + i; float g = ss(.42f + p->d, 1.15f + p->d, u), k = 120 * g, c = 2.6f + 19.4f * g; V3 f1 = field(v3(p->p.x * .13f, p->p.y * .13f - u * .5f, p->p.z * .13f + 9)), f2 = field(v3(p->p.x * .42f + 5, p->p.y * .42f - u * 1.1f, p->p.z * .42f)); V3 f = mul(add(mul(f1, 1.f), mul(f2, .62f)), 88 * (1 - g) * ss(0, .16f, u)); f.z *= .45f; { float X = p->p.x + 0.5f, Y = p->p.y - 9.5f, h = (1 - g) * ss(.05f, .45f, u); f.x += (-Y * 9.5f - X * 13) * h; f.y += (X * 9.5f - Y * 11) * h + 7 * (1 - g); f.z -= p->p.z * 6 * h; }
            V3 a = add(add(mul(sub(p->T, p->p), k), mul(p->v, -c)), f); p->v = add(p->v, mul(a, dt)); p->p = add(p->p, mul(p->v, dt)); } simt += dt; }
}
static V3 DU[420];
static void lockup(float t) {
    void_(t, 960); Cam k0 = camd(t + SHUT / 2); float x, y, z, u = t - 12, fl = 1 - ss(.15f, .9f, u);
    for (int i = 0; i < NP; i++) { if (PA) PA[i].q = PA[i].p; } psim(t); for (int i = 0; i < NP; i++) PA[i].q = PA[i].p; psim(t + SHUT);
    int N = u < 1.9f ? 5 : 2; float w = 1.f / N, pa = 1 - ss(2.02f, 2.45f, u), sol = ss(1.86f, 2.12f, u);
    if (fl > 0) floord(&k0, 1, fl);
    if (u < .22f) { float a = 1 - ss(0, .22f, u), d = -90 * ei(u / .22f, 2); number(VSUM, 58, 452 + d, 1, WHITE, a, 1); put(M_VIEWS, 62, 530 + d, 1, (C3){.66f, .67f, .66f}, a, ALL); put(M_YT, 62, 584 + d, 1, (C3){.33f, .35f, .37f}, a, ALL); flushl(); }
    if (pa > 0) for (int s = 0; s < N; s++) { Cam k = camd(t + (s + .5f) * SHUT / N); float f = (s + .5f) / N;
        for (int i = 0; i < NP; i++) { Part *p = PA + i; V3 q = add(mul(p->q, 1 - f), mul(p->p, f)); if (!prj(&k, q, &x, &y, &z)) continue; float g = ss(.6f + p->d, 1.3f + p->d, u), sp = sqrtf(dot(p->v, p->v)), co = 34 * fabsf(1 - k.focus / z), r = .80f * p->sz * k.focus / z, L = (.20f + .014f * fminf(sp, 30) + .12f * g) * w * pa * (mx(.50f, 1, ss(0, .28f, u)) + 1.5f * expf(-u * 15)); C3 c = cx(cx(p->c, (C3){1, .44f, .16f}, cl(sp * .022f) * (1 - g)), (C3){1.05f, .99f, .92f}, g);
            if (co > 30) co = 30; if (co > 3.5f) { if ((i + s) % 4) continue; L *= 4; } spl(x, y, r, co, L * 1.25f, c); } }
    if (u < .5f) shade(1430, 1760, .85f * (1 - ss(0, .5f, u)));
    // пыль в воздухе
    float da = ss(1.2f, 2.2f, u); for (int i = 0; i < 420; i++) { V3 p = add(DU[i], v3(sinf(t * .31f + i) * .5f, t * .16f - 2.2f, cosf(t * .27f + i * 2) * .5f)); if (prj(&k0, p, &x, &y, &z)) spl(x, y, 1.5f * k0.focus / z, fminf(24, 60 * fabsf(1 - k0.focus / z)), .34f * da * (.4f + .6f * sinf(i * 7.f + t * 1.3f) * sinf(i * 7.f + t * 1.3f)), i % 9 ? (C3){.75f, .82f, .9f} : (C3){1, .25f, .18f}); }
    // название — чистыми буквами поверх частиц, блик слева направо
    float s = (k0.F / k0.focus) / S0; int fx = 0; (void)fx; float ox = 540 + (TX - 540) * s, o1 = 900 + (TB1 - 900) * s, o2 = 900 + (TB2 - 900) * s;
    if (sol > 0) { put(M_BEZ, ox, o1, s, WHITE, sol, ALL); put(M_SKAZOK, ox, o2, s, WHITE, sol, ALL); float xs = mx(-320, 1400, lin(2.05f, 2.75f, u)); for (int j = ly0; j < ly1; j++) for (int i = 0; i < W; i++) { float *q = lay + (j * W + i) * 4; if (q[3] <= 0) continue; float d = (i - xs + (j - 960) * .35f) / 62, g = 1 + 1.9f * expf(-d * d); q[0] *= g; q[1] *= g; q[2] *= g * .97f; } flushl(); }
    static const C3 DC[3] = {{.047f, .515f, .156f}, {.888f, .397f, .044f}, {.323f, .352f, .392f}};
    for (int i = 0; i < 3; i++) { float ti = 2.25f + i * .125f, g = u < ti ? 0 : 1 + .8f * expf(-(u - ti) * 9) * cosf((u - ti) * 22), cxp = 540 + (112 + i * 62 - 540) * s, cyp = 900 + (1186 - 900) * s; if (g > 0) { spl(cxp, cyp, 17 * s * fmaxf(.2f, g), 0, 1.5f, DC[i]); float rp = lin(ti, ti + .5f, u); for (int a = 0; a < 220 && rp < 1; a++) spl(cxp + (17 + 60 * eo(rp, 2)) * cosf(a * 2 * PI / 220), cyp + (17 + 60 * eo(rp, 2)) * sinf(a * 2 * PI / 220), .8f, 0, .8f * (1 - rp), DC[i]); } }
    float a1 = eo(lin(2.45f, 2.9f, u), 4), a2 = eo(lin(2.6f, 3.05f, u), 4); put(M_E1, 540 + (92 - 540) * s, 900 + (1312 - 900) * s + (1 - a1) * 26, s, (C3){.80f, .79f, .76f}, a1, ALL); put(M_E2, 540 + (92 - 540) * s, 900 + (1378 - 900) * s + (1 - a2) * 26, s, (C3){.36f, .38f, .40f}, a2, ALL); flushl();
}

// ---------- кадр ----------
static void hud(float t, float a) {                                                         // тонкая рамка: имя, таймкод, метки углов
    C3 c = {.38f, .40f, .42f}; put(M_HUD, 60, 104, 1, c, a, ALL); int f = (int)(t * FPS + .5f), n[4] = {f / FPS / 10, f / FPS % 10, f % FPS / 10, f % FPS % 10}; float x = W - 60 - HADV * 5;
    for (int i = 0; i < 4; i++) { put(M_H0 + n[i], x, 104, 1, c, a, ALL); x += HADV; if (i == 1) { put(M_HC, x + HADV * .32f, 104, 1, c, a, ALL); x += HADV; } } flushl();
    for (int i = 0; i < 4; i++) { float cxx = i & 1 ? W - 34 : 34, cyy = i & 2 ? H - 62 : 62, sx = i & 1 ? -1 : 1, sy = i & 2 ? -1 : 1; seg(cxx, cyy, cxx + 22 * sx, cyy, .7f, 0, .26f * a, WHITE); seg(cxx, cyy, cxx, cyy + 22 * sy, .7f, 0, .26f * a, WHITE); }
}
static void frame(float t) {
    if (t < 2.999f) titles(t);
    else if (t < 8.96f) world(t);
    else if (t < 9.38f) { float x, y, z; Cam k = camw(8.96f); prj(&k, BRUS, &x, &y, &z); world(t); memcpy(tmp, acc, sizeof acc); data(t); float u = lin(8.96f, 9.38f, t), r = 30 + 2100 * ei(u, 1.9f);      // круговая волна из Брюсселя открывает следующую сцену
        for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) { float d = hypotf(i - x, j - y), m = cl((r - d) / (6 + 60 * u) + .5f), g = expf(-powf((d - r) / (7 + 34 * u), 2)) * 2.4f * (1 - u * .5f); float *p = acc + (j * W + i) * 3, *q = tmp + (j * W + i) * 3; p[0] = mx(q[0], p[0], m) + g; p[1] = mx(q[1], p[1], m) + g * .20f; p[2] = mx(q[2], p[2], m) + g * .14f; } }
    else if (t < 11.999f) data(t);
    else lockup(t);
    if (t < 3) caption(0, .12f, 2.45f, t);
    if (t >= 3 && t < 6) { shade(1400, 1760, .55f); caption(1, 3.15f, 5.75f, t); }
    if (t >= 6 && t < 9.2f) caption(2, 6.3f, 8.98f, t);
    if (t >= 9 && t < 12.2f) caption(3, 9.3f, 12.f, t);
    if (t >= 12) caption(4, 12.12f, 13.95f, t);
    flushl(); hud(t, t > 13.9f ? 1 - .55f * ss(13.9f, 14.4f, t) : 1);
    float fl = 1 + .9f * hit(t, 0, 20) + 1.1f * hit(t, 1.5f, 16) + .5f * hit(t, 12, 12) + .35f * hit(t, 13.98f, 9); if (fl > 1.01f) for (int i = 0; i < W * H * 3; i++) acc[i] *= fl;
}

// ---------- плёнка: ореолы, виньетка, кривая, зерно ----------
static void post(int f, uint8_t *out) {
    enum { LV = 6 }; static float *b[LV + 1], *up; int w[LV + 1], h[LV + 1]; w[0] = W; h[0] = H; for (int l = 1; l <= LV; l++) { w[l] = (w[l - 1] + 1) / 2; h[l] = (h[l - 1] + 1) / 2; }
    if (!b[1]) { for (int l = 1; l <= LV; l++) b[l] = malloc((size_t)w[l] * h[l] * 12); up = malloc((size_t)w[1] * h[1] * 12); }
    for (int j = 0; j < h[1]; j++) for (int i = 0; i < w[1]; i++) for (int c = 0; c < 3; c++) { int i2 = i * 2 + 1 < W ? i * 2 + 1 : i * 2, j2 = j * 2 + 1 < H ? j * 2 + 1 : j * 2; float v = (acc[(j * 2 * W + i * 2) * 3 + c] + acc[(j * 2 * W + i2) * 3 + c] + acc[(j2 * W + i * 2) * 3 + c] + acc[(j2 * W + i2) * 3 + c]) * .25f; float k = v > .98f ? (v - .98f) : 0; b[1][(j * w[1] + i) * 3 + c] = fminf(12, k * 1.15f + v * .035f); }
    for (int l = 2; l <= LV; l++) for (int j = 0; j < h[l]; j++) for (int i = 0; i < w[l]; i++) for (int c = 0; c < 3; c++) { float s = 0, n = 0; for (int q = -1; q <= 2; q++) for (int p = -1; p <= 2; p++) { int x = i * 2 + p, y = j * 2 + q; if (x < 0 || y < 0 || x >= w[l - 1] || y >= h[l - 1]) continue; float k = (p == 0 || p == 1 ? 3 : 1) * (q == 0 || q == 1 ? 3 : 1); s += k * b[l - 1][(y * w[l - 1] + x) * 3 + c]; n += k; } b[l][(j * w[l] + i) * 3 + c] = s / n; }
    static const float WT[LV + 1] = {0, .30f, .34f, .36f, .36f, .34f, .30f};
    for (int l = LV; l > 1; l--) for (int j = 0; j < h[l - 1]; j++) for (int i = 0; i < w[l - 1]; i++) { float x = (i + .5f) / 2 - .5f, y = (j + .5f) / 2 - .5f; int x0 = (int)floorf(x), y0 = (int)floorf(y); float fx = x - x0, fy = y - y0; int x1 = x0 + 1 < w[l] ? x0 + 1 : w[l] - 1, y1 = y0 + 1 < h[l] ? y0 + 1 : h[l] - 1; if (x0 < 0) x0 = 0; if (y0 < 0) y0 = 0;
        for (int c = 0; c < 3; c++) { float v = (b[l][(y0 * w[l] + x0) * 3 + c] * (1 - fx) + b[l][(y0 * w[l] + x1) * 3 + c] * fx) * (1 - fy) + (b[l][(y1 * w[l] + x0) * 3 + c] * (1 - fx) + b[l][(y1 * w[l] + x1) * 3 + c] * fx) * fy; float *d = &b[l - 1][(j * w[l - 1] + i) * 3 + c]; *d = *d * WT[l - 1] + v * (l == LV ? WT[LV] : 1); } }
    static float gm[4098]; if (gm[4096] < 1) for (int i = 0; i <= 4096; i++) { float x = i / 4096.f; x = x < .0031308f ? 12.92f * x : 1.055f * powf(x, 1 / 2.4f) - .055f; gm[i] = x * 255; gm[4097] = 255; }
    uint32_t s = 88172645u + f * 2654435761u; if (!s) s = 1;
    for (int j = 0; j < H; j++) for (int i = 0; i < W; i++) {
        float dx = (i - W / 2) / (float)W, dy = (j - H / 2) / (float)W, r2 = dx * dx + dy * dy, ca = r2 * 2.6f, vg = 1 - .30f * r2; float v[3];
        for (int c = 0; c < 3; c++) { float o = c == 0 ? ca : c == 2 ? -ca : 0, x = i + dx * o * 1.6f, y = j + dy * o * 1.6f; x = x < 0 ? 0 : x > W - 1.01f ? W - 1.01f : x; y = y < 0 ? 0 : y > H - 1.01f ? H - 1.01f : y; int x0 = (int)x, y0 = (int)y; float fx = x - x0, fy = y - y0; const float *p = acc + (y0 * W + x0) * 3 + c;
            float a = c == 1 ? p[0] : (p[0] * (1 - fx) + p[3] * fx) * (1 - fy) + (p[W * 3] * (1 - fx) + p[W * 3 + 3] * fx) * fy;
            float u = (i + .5f) / 2 - .5f, q = (j + .5f) / 2 - .5f; int u0 = u < 0 ? 0 : (int)u, q0 = q < 0 ? 0 : (int)q, u1 = u0 + 1 < w[1] ? u0 + 1 : u0, q1 = q0 + 1 < h[1] ? q0 + 1 : q0; float fu = u - u0, fq = q - q0; if (fu < 0) fu = 0; if (fq < 0) fq = 0;
            float g = (b[1][(q0 * w[1] + u0) * 3 + c] * (1 - fu) + b[1][(q0 * w[1] + u1) * 3 + c] * fu) * (1 - fq) + (b[1][(q1 * w[1] + u0) * 3 + c] * (1 - fu) + b[1][(q1 * w[1] + u1) * 3 + c] * fu) * fq;
            v[c] = (a + g * (c == 0 ? .62f : c == 1 ? .50f : .47f)) * vg; }
        s ^= s << 13; s ^= s >> 17; s ^= s << 5; float n = ((int)(s & 1023) + (int)((s >> 10) & 1023) - 1023) / 1023.f;
        for (int c = 0; c < 3; c++) { float x = 1 - expf(-1.92f * v[c]); x = x * (.93f + .07f * x) ; float q = cl(x) * 4096; int e = (int)q; float y = gm[e] + (gm[e + 1] - gm[e]) * (q - e) + n * 2.1f + .5f; out[(j * W + i) * 3 + c] = y < 0 ? 0 : y > 255 ? 255 : (uint8_t)y; }
    }
}

// ---------- запуск ----------
static void *rd(const char *p, size_t n) { FILE *f = fopen(p, "rb"); if (!f) { perror(p); exit(1); } void *b = malloc(n); if (fread(b, 1, n, f) != n) { fprintf(stderr, "мало данных: %s\n", p); exit(1); } fclose(f); return b; }
int main(int ac, char **av) {
    FILE *f = fopen("bin/masks.bin", "rb"); int n; if (fread(&n, 4, 1, f) != 1 || n != NMASK) return 1;
    for (int i = 0; i < n; i++) { int q[3]; if (fread(q, 4, 3, f) != 3) return 1; Mask *m = MK + i; m->w = q[0]; m->h = q[1]; m->base = q[2]; m->mw[0] = q[0]; m->mh[0] = q[1]; m->mp[0] = malloc((size_t)q[0] * q[1]); if (!fread(m->mp[0], (size_t)q[0] * q[1], 1, f)) return 1; m->nm = 1;
        for (int l = 1; l < 7 && m->mw[l - 1] > 8 && m->mh[l - 1] > 8; l++) { int w = m->mw[l - 1] / 2, h = m->mh[l - 1] / 2; m->mw[l] = w; m->mh[l] = h; m->mp[l] = malloc((size_t)w * h); const uint8_t *s = m->mp[l - 1]; int sw = m->mw[l - 1]; for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) m->mp[l][y * w + x] = (s[y * 2 * sw + x * 2] + s[y * 2 * sw + x * 2 + 1] + s[(y * 2 + 1) * sw + x * 2] + s[(y * 2 + 1) * sw + x * 2 + 1] + 2) / 4; m->nm++; } }
    fclose(f);
    float *p = rd("bin/land.f32", sizeof land); memcpy(land, p, sizeof land); free(p); p = rd("bin/near.f32", sizeof near_); memcpy(near_, p, sizeof near_); free(p); p = rd("bin/lights.f32", sizeof light); memcpy(light, p, sizeof light); free(p);
    code[0] = rd("bin/code.rgb", (size_t)CODEW * CODEH * 3); for (int l = 1; l < 4; l++) { int w = CODEW >> l, h = CODEH >> l, sw = CODEW >> (l - 1); code[l] = malloc((size_t)w * h * 3); for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) for (int c = 0; c < 3; c++) { const uint8_t *s = code[l - 1] + (y * 2 * sw + x * 2) * 3 + c; code[l][(y * w + x) * 3 + c] = (s[0] + s[3] + s[sw * 3] + s[sw * 3 + 3] + 2) / 4; } }
    KYIV = geo(30.523f, 50.45f); BRUS = geo(4.352f, 50.847f); SUN = nrm(geo(-104, 16)); static const float E[7][2] = {{-77, 38.9f}, {-.1f, 51.5f}, {139.7f, 35.7f}, {31.2f, 30}, {77.2f, 28.6f}, {18, 59.3f}, {-46.6f, -23.5f}}; for (int i = 0; i < 7; i++) ENDS[i] = geo(E[i][0], E[i][1]);
    f = fopen("bin/lines.bin", "rb"); if (!f || fread(&nline, 4, 1, f) != 1) return 1; ln = malloc(nline * 4); lk = malloc(nline * 4); lp = malloc(nline * 8); la = malloc(nline * 8); for (int i = 0; i < nline; i++) { int q[2]; if (fread(q, 4, 2, f) != 2) return 1; ln[i] = q[0]; lk[i] = q[1]; lp[i] = malloc(q[0] * 12); la[i] = malloc(q[0] * 4); if (fread(lp[i], 12, q[0], f) != (size_t)q[0]) return 1; for (int j = 0; j < q[0]; j++) la[i][j] = acosf(fminf(1, dot(lp[i][j], KYIV))); } fclose(f);
    for (int i = 0; i < 2800; i++) { V3 d = nrm(v3(gau(), gau(), gau())); STAR[i] = d; SB[i] = .10f + 1.6f * powf(rnd(), 7); } for (int i = 0; i < 420; i++) DU[i] = v3((rnd() - .5f) * 34, rnd() * 34 - 8, (rnd() - .5f) * 34);
    for (int i = 0; i < NCOL; i++) { CH[i] = VIEWS[i] / 5800.f * UN; if (VIEWS[i] > VIEWS[IMAX]) IMAX = i; } KS = 960.f / MK[M_KOD].w; Y1 = 800; Y2 = Y1 + 40 + MK[M_KAMERY].h; YK = Y1 + 42 + MK[M_KOD].base * KS;
    int a = ac > 1 ? atoi(av[1]) : 0, b = ac > 2 ? atoi(av[2]) : 480, st = ac > 3 ? atoi(av[3]) : 1; uint8_t *o = malloc(W * H * 3);
    for (int i = a; i < b; i += st) { memset(acc, 0, sizeof acc); frame(i / (float)FPS); post(i, o); if (fwrite(o, W * H * 3, 1, stdout) != 1) return 1; fflush(stdout); }
    return 0;
}
