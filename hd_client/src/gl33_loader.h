/* Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
 * Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
 * See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
 * third-party platform/lobby integration, and rebranded redistribution are prohibited. */
/* Minimal OpenGL 3.3 Core function loader via SDL_GL_GetProcAddress (links only opengl32.lib). */
#ifndef YYH_GL33_LOADER_H
#define YYH_GL33_LOADER_H

#include <stdint.h>
#include <stddef.h>
#include "sdl2_dyn.h"

#ifdef __APPLE__
#ifndef GL_SILENCE_DEPRECATION
#define GL_SILENCE_DEPRECATION
#endif
#include <OpenGL/gl3.h>

static int gl33_load(SDL2API *sdl) {
    (void)sdl;
    return 1;
}
#else
#include <GL/gl.h>
#ifndef APIENTRY
#define APIENTRY
#endif

typedef char GLchar;
typedef ptrdiff_t GLsizeiptr;
typedef ptrdiff_t GLintptr;

#define GL_FRAGMENT_SHADER        0x8B30
#define GL_VERTEX_SHADER          0x8B31
#define GL_COMPILE_STATUS         0x8B81
#define GL_LINK_STATUS            0x8B82
#define GL_TEXTURE0               0x84C0
#define GL_TEXTURE1               0x84C1
#define GL_TEXTURE2               0x84C2
#define GL_TEXTURE3               0x84C3
#define GL_TEXTURE4               0x84C4
#define GL_CLAMP_TO_EDGE          0x812F
#define GL_R8                     0x8229
#define GL_RG32F                  0x8230
#define GL_RED                    0x1903
#define GL_RG                     0x8227
#define GL_RGBA16F                0x881A
#define GL_FRAMEBUFFER            0x8D40
#define GL_COLOR_ATTACHMENT0      0x8CE0
#define GL_FRAMEBUFFER_COMPLETE   0x8CD5
#define GL_ARRAY_BUFFER           0x8892
#define GL_STATIC_DRAW            0x88E4
#define GL_DYNAMIC_DRAW           0x88E8

typedef GLuint (APIENTRY *PFN_glCreateShader)(GLenum);
typedef void   (APIENTRY *PFN_glShaderSource)(GLuint, GLsizei, const GLchar **, const GLint *);
typedef void   (APIENTRY *PFN_glCompileShader)(GLuint);
typedef void   (APIENTRY *PFN_glGetShaderiv)(GLuint, GLenum, GLint *);
typedef void   (APIENTRY *PFN_glGetShaderInfoLog)(GLuint, GLsizei, GLsizei *, GLchar *);
typedef void   (APIENTRY *PFN_glDeleteShader)(GLuint);
typedef GLuint (APIENTRY *PFN_glCreateProgram)(void);
typedef void   (APIENTRY *PFN_glAttachShader)(GLuint, GLuint);
typedef void   (APIENTRY *PFN_glLinkProgram)(GLuint);
typedef void   (APIENTRY *PFN_glGetProgramiv)(GLuint, GLenum, GLint *);
typedef void   (APIENTRY *PFN_glGetProgramInfoLog)(GLuint, GLsizei, GLsizei *, GLchar *);
typedef void   (APIENTRY *PFN_glUseProgram)(GLuint);
typedef void   (APIENTRY *PFN_glDeleteProgram)(GLuint);
typedef GLint  (APIENTRY *PFN_glGetUniformLocation)(GLuint, const GLchar *);
typedef void   (APIENTRY *PFN_glUniform1i)(GLint, GLint);
typedef void   (APIENTRY *PFN_glUniform1f)(GLint, GLfloat);
typedef void   (APIENTRY *PFN_glUniform2f)(GLint, GLfloat, GLfloat);
typedef void   (APIENTRY *PFN_glUniform3f)(GLint, GLfloat, GLfloat, GLfloat);
typedef void   (APIENTRY *PFN_glUniform4f)(GLint, GLfloat, GLfloat, GLfloat, GLfloat);
typedef void   (APIENTRY *PFN_glUniform4fv)(GLint, GLsizei, const GLfloat *);
typedef void   (APIENTRY *PFN_glUniform1fv)(GLint, GLsizei, const GLfloat *);
typedef void   (APIENTRY *PFN_glActiveTexture)(GLenum);
typedef void   (APIENTRY *PFN_glGenVertexArrays)(GLsizei, GLuint *);
typedef void   (APIENTRY *PFN_glBindVertexArray)(GLuint);
typedef void   (APIENTRY *PFN_glGenBuffers)(GLsizei, GLuint *);
typedef void   (APIENTRY *PFN_glBindBuffer)(GLenum, GLuint);
typedef void   (APIENTRY *PFN_glBufferData)(GLenum, GLsizeiptr, const void *, GLenum);
typedef void   (APIENTRY *PFN_glVertexAttribPointer)(GLuint, GLint, GLenum, GLboolean, GLsizei, const void *);
typedef void   (APIENTRY *PFN_glEnableVertexAttribArray)(GLuint);
typedef void   (APIENTRY *PFN_glGenFramebuffers)(GLsizei, GLuint *);
typedef void   (APIENTRY *PFN_glBindFramebuffer)(GLenum, GLuint);
typedef void   (APIENTRY *PFN_glFramebufferTexture2D)(GLenum, GLenum, GLenum, GLuint, GLint);
typedef GLenum (APIENTRY *PFN_glCheckFramebufferStatus)(GLenum);

static PFN_glCreateShader          glCreateShader;
static PFN_glShaderSource          glShaderSource;
static PFN_glCompileShader         glCompileShader;
static PFN_glGetShaderiv           glGetShaderiv;
static PFN_glGetShaderInfoLog      glGetShaderInfoLog;
static PFN_glDeleteShader          glDeleteShader;
static PFN_glCreateProgram         glCreateProgram;
static PFN_glAttachShader          glAttachShader;
static PFN_glLinkProgram           glLinkProgram;
static PFN_glGetProgramiv          glGetProgramiv;
static PFN_glGetProgramInfoLog     glGetProgramInfoLog;
static PFN_glUseProgram            glUseProgram;
static PFN_glDeleteProgram         glDeleteProgram;
static PFN_glGetUniformLocation    glGetUniformLocation;
static PFN_glUniform1i             glUniform1i;
static PFN_glUniform1f             glUniform1f;
static PFN_glUniform2f             glUniform2f;
static PFN_glUniform3f             glUniform3f;
static PFN_glUniform4f             glUniform4f;
static PFN_glUniform4fv            glUniform4fv;
static PFN_glUniform1fv            glUniform1fv;
static PFN_glActiveTexture         glActiveTexture;
static PFN_glGenVertexArrays       glGenVertexArrays;
static PFN_glBindVertexArray       glBindVertexArray;
static PFN_glGenBuffers            glGenBuffers;
static PFN_glBindBuffer            glBindBuffer;
static PFN_glBufferData            glBufferData;
static PFN_glVertexAttribPointer   glVertexAttribPointer;
static PFN_glEnableVertexAttribArray glEnableVertexAttribArray;
static PFN_glGenFramebuffers       glGenFramebuffers;
static PFN_glBindFramebuffer       glBindFramebuffer;
static PFN_glFramebufferTexture2D  glFramebufferTexture2D;
static PFN_glCheckFramebufferStatus glCheckFramebufferStatus;

static int gl33_load(SDL2API *sdl) {
#define GL_SYM(fn) do { *(void**)(&fn) = sdl->GL_GetProcAddress(#fn); if (!fn) return 0; } while (0)
    GL_SYM(glCreateShader);
    GL_SYM(glShaderSource);
    GL_SYM(glCompileShader);
    GL_SYM(glGetShaderiv);
    GL_SYM(glGetShaderInfoLog);
    GL_SYM(glDeleteShader);
    GL_SYM(glCreateProgram);
    GL_SYM(glAttachShader);
    GL_SYM(glLinkProgram);
    GL_SYM(glGetProgramiv);
    GL_SYM(glGetProgramInfoLog);
    GL_SYM(glUseProgram);
    GL_SYM(glDeleteProgram);
    GL_SYM(glGetUniformLocation);
    GL_SYM(glUniform1i);
    GL_SYM(glUniform1f);
    GL_SYM(glUniform2f);
    GL_SYM(glUniform3f);
    GL_SYM(glUniform4f);
    GL_SYM(glUniform4fv);
    GL_SYM(glUniform1fv);
    GL_SYM(glActiveTexture);
    GL_SYM(glGenVertexArrays);
    GL_SYM(glBindVertexArray);
    GL_SYM(glGenBuffers);
    GL_SYM(glBindBuffer);
    GL_SYM(glBufferData);
    GL_SYM(glVertexAttribPointer);
    GL_SYM(glEnableVertexAttribArray);
    GL_SYM(glGenFramebuffers);
    GL_SYM(glBindFramebuffer);
    GL_SYM(glFramebufferTexture2D);
    GL_SYM(glCheckFramebufferStatus);
#undef GL_SYM
    return 1;
}
#endif /* __APPLE__ */

#endif /* YYH_GL33_LOADER_H */
