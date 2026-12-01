/*
 * ILCE-6700 co-sim time base (milestone M1): an opt-in virtual-time barrier clock.
 *
 * The AP machine (sony-a6700) and the CP machine (sony-a6700-cp) are two QEMU
 * processes; the host harness bridges their typed link.  Each machine is
 * deterministic only under -icount, and even then the moment a link frame is
 * delivered depends on host scheduling.  This header gives both machines the
 * same, tiny, observer-light mechanism for a lockstep time base:
 *
 *   timebase-quantum-ns=Q   (uint64, default 0 = off, no timer, no behaviour change)
 *
 * With Q > 0 a QEMU_CLOCK_VIRTUAL timer fires at every multiple of Q virtual
 * nanoseconds and requests RUN_STATE_PAUSED (QMP STOP event).  The machine then
 * stays paused until the harness issues `cont` over QMP.  Between the STOP and
 * the `cont` the harness releases the link frames it held, so every frame is
 * delivered at an epoch boundary and the delivery instant is a function of
 * guest time alone (tools/research/a6700_timebase.py, docs: M1 note).
 *
 * Read-only QOM properties on /machine (QMP qom-get), for the harness and for
 * the AP/CP skew record in harness.json:
 *   timebase-epoch   number of boundaries reached so far
 *   vclock-ns        QEMU_CLOCK_VIRTUAL now, in nanoseconds
 *
 * [I] The stop is exact in virtual time: the timer runs in the main loop, which
 * holds the BQL from the timer callback until the run-state check, so the vCPU
 * thread cannot execute past the boundary.  Under icount the instruction count at
 * each boundary (QMP query-replay icount) is therefore comparable between runs;
 * that comparison is the repeatability check.  It has not been run yet [U].
 *
 * The header is included by both machines; with Q = 0 nothing is created.
 */
#ifndef A6700_TIMEBASE_H
#define A6700_TIMEBASE_H

#include "qemu/osdep.h"
#include "qemu/error-report.h"
#include "qemu/timer.h"
#include "qapi/error.h"
#include "qapi/visitor.h"
#include "qom/object.h"
#include "system/runstate.h"

typedef struct A6700Timebase {
    uint64_t quantum_ns;   /* 0 = off */
    uint64_t epoch;
    int64_t next_ns;
    QEMUTimer *timer;
} A6700Timebase;

static void a6700_timebase_fire(void *opaque)
{
    A6700Timebase *tb = opaque;

    tb->epoch++;
    tb->next_ns += (int64_t)tb->quantum_ns;
    timer_mod(tb->timer, tb->next_ns);
    /* Deferred stop: the main loop calls vm_stop() before it polls again. */
    qemu_system_vmstop_request_prepare();
    qemu_system_vmstop_request(RUN_STATE_PAUSED);
}

/* Call once at the end of machine init; a no-op while quantum_ns is 0. */
static inline void a6700_timebase_start(A6700Timebase *tb, const char *who)
{
    int64_t now;

    if (!tb->quantum_ns) {
        return;
    }
    now = qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL);
    tb->next_ns = (now / (int64_t)tb->quantum_ns + 1) * (int64_t)tb->quantum_ns;
    tb->timer = timer_new_ns(QEMU_CLOCK_VIRTUAL, a6700_timebase_fire, tb);
    timer_mod(tb->timer, tb->next_ns);
    error_printf("%s: timebase lockstep on: pause every %" PRIu64 " virtual ns "
                 "(first boundary at %" PRId64 " ns); the harness must `cont`\n",
                 who, tb->quantum_ns, tb->next_ns);
}

/*
 * Generates the three property accessors and a registration helper for a machine
 * state type that has an `A6700Timebase tb` member.  `pfx` names the functions.
 */
#define A6700_TIMEBASE_DEFINE_PROPS(pfx, StateType)                                  \
static void pfx##_tb_get_quantum(Object *obj, Visitor *v, const char *name,         \
                                 void *opaque, Error **errp)                         \
{                                                                                    \
    uint64_t val = ((StateType *)obj)->tb.quantum_ns;                                \
    visit_type_uint64(v, name, &val, errp);                                          \
}                                                                                    \
static void pfx##_tb_set_quantum(Object *obj, Visitor *v, const char *name,         \
                                 void *opaque, Error **errp)                         \
{                                                                                    \
    uint64_t val;                                                                    \
    if (!visit_type_uint64(v, name, &val, errp)) {                                   \
        return;                                                                      \
    }                                                                                \
    ((StateType *)obj)->tb.quantum_ns = val;                                         \
}                                                                                    \
static void pfx##_tb_get_epoch(Object *obj, Visitor *v, const char *name,           \
                               void *opaque, Error **errp)                           \
{                                                                                    \
    uint64_t val = ((StateType *)obj)->tb.epoch;                                     \
    visit_type_uint64(v, name, &val, errp);                                          \
}                                                                                    \
static void pfx##_tb_get_vclock(Object *obj, Visitor *v, const char *name,          \
                                void *opaque, Error **errp)                          \
{                                                                                    \
    int64_t val = qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL);                             \
    visit_type_int(v, name, &val, errp);                                             \
}                                                                                    \
static void pfx##_tb_class_props(ObjectClass *oc)                                    \
{                                                                                    \
    object_class_property_add(oc, "timebase-quantum-ns", "uint64",                   \
                              pfx##_tb_get_quantum, pfx##_tb_set_quantum,            \
                              NULL, NULL);                                           \
    object_class_property_set_description(oc, "timebase-quantum-ns",                 \
        "M1 lockstep time base: pause the VM at every multiple of this many "       \
        "virtual ns until the harness issues cont (default 0: off)");                \
    object_class_property_add(oc, "timebase-epoch", "uint64",                        \
                              pfx##_tb_get_epoch, NULL, NULL, NULL);                 \
    object_class_property_set_description(oc, "timebase-epoch",                      \
        "Read-only: lockstep boundaries reached so far");                            \
    object_class_property_add(oc, "vclock-ns", "int",                                \
                              pfx##_tb_get_vclock, NULL, NULL, NULL);                \
    object_class_property_set_description(oc, "vclock-ns",                           \
        "Read-only: QEMU_CLOCK_VIRTUAL in ns (the AP/CP skew source)");              \
}

#endif /* A6700_TIMEBASE_H */
