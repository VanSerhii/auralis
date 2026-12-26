/* Copyright (c) 2018 Gregor Richards
 * Copyright (c) 2017 Mozilla */
/*
   Redistribution and use in source and binary forms, with or without
   modification, are permitted provided that the following conditions
   are met:

   - Redistributions of source code must retain the above copyright
   notice, this list of conditions and the following disclaimer.

   - Redistributions in binary form must reproduce the above copyright
   notice, this list of conditions and the following disclaimer in the
   documentation and/or other materials provided with the distribution.

   THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
   ``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
   LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
   A PARTICULAR PURPOSE ARE DISCLAIMED.  IN NO EVENT SHALL THE FOUNDATION OR
   CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
   EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
   PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
   PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
   LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
   NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
   SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
*/

#ifndef NSR_H
#define NSR_H 1

#include <stdio.h>

#ifdef __cplusplus
extern "C" {
#endif

#ifndef NSR_EXPORT
# if defined(WIN32)
#  if defined(NSR_BUILD) && defined(DLL_EXPORT)
#   define NSR_EXPORT __declspec(dllexport)
#  else
#   define NSR_EXPORT
#  endif
# elif defined(__GNUC__) && defined(NSR_BUILD)
#  define NSR_EXPORT __attribute__ ((visibility ("default")))
# else
#  define NSR_EXPORT
# endif
#endif

typedef struct DenoiseState DenoiseState;
typedef struct RNNModel RNNModel;

/**
 * Return the size of DenoiseState
 */
NSR_EXPORT int nsr_get_size();

/**
 * Return the number of samples processed by nsr_process_frame at a time
 */
NSR_EXPORT int nsr_get_frame_size();

/**
 * Initializes a pre-allocated DenoiseState
 *
 * If model is NULL the default model is used.
 *
 * See: nsr_create() and nsr_model_from_file()
 */
NSR_EXPORT int nsr_init(DenoiseState *st, RNNModel *model);

/**
 * Allocate and initialize a DenoiseState
 *
 * If model is NULL the default model is used.
 *
 * The returned pointer MUST be freed with nsr_destroy().
 */
NSR_EXPORT DenoiseState *nsr_create(RNNModel *model);

/**
 * Free a DenoiseState produced by nsr_create.
 *
 * The optional custom model must be freed by nsr_model_free() after.
 */
NSR_EXPORT void nsr_destroy(DenoiseState *st);

/**
 * Denoise a frame of samples
 *
 * in and out must be at least nsr_get_frame_size() large.
 */
NSR_EXPORT float nsr_process_frame(DenoiseState *st, float *out, const float *in);

/**
 * Load a model from a file
 *
 * It must be deallocated with nsr_model_free()
 */
NSR_EXPORT RNNModel *nsr_model_from_file(FILE *f);

/**
 * Free a custom model
 *
 * It must be called after all the DenoiseStates referring to it are freed.
 */
NSR_EXPORT void nsr_model_free(RNNModel *model);

#ifdef __cplusplus
}
#endif

#endif
