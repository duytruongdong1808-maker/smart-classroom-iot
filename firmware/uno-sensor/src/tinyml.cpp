#include "tinyml.h"
#include "tinyml_model.h"
#include <Arduino.h>
#include <math.h>
#if TINYML_MODEL_AVAILABLE || defined(TINYML_FORCE_COMPILE)
#include <tensorflow/lite/micro/micro_interpreter.h>
#include <tensorflow/lite/micro/micro_error_reporter.h>
#include <tensorflow/lite/micro/micro_mutable_op_resolver.h>
#include <tensorflow/lite/schema/schema_generated.h>
#endif

struct Sample {
  float temp;
  float hum;
  float light;
  uint8_t pir;
  uint8_t valid;
};

RTC_DATA_ATTR static Sample window[10];
RTC_DATA_ATTR static uint8_t count = 0;
RTC_DATA_ATTR static uint8_t next = 0;

#if TINYML_MODEL_AVAILABLE || defined(TINYML_FORCE_COMPILE)
static uint8_t arena[TINYML_ARENA_SIZE] __attribute__((aligned(16)));
static tflite::MicroInterpreter *interpreter = nullptr;

static bool setupModel() {
  if (interpreter) {
    return true;
  }
#ifdef TINYML_FORCE_COMPILE
  volatile unsigned int modelLength = g_tinyml_model_len;
  if (!modelLength) {
    return false;
  }
#else
  if (!g_tinyml_model_len) {
    return false;
  }
#endif
  const tflite::Model *model = tflite::GetModel(g_tinyml_model);
  if (model->version() != TFLITE_SCHEMA_VERSION) {
    return false;
  }
  static tflite::MicroMutableOpResolver<6> resolver;
  if (resolver.AddFullyConnected() != kTfLiteOk ||
      resolver.AddRelu() != kTfLiteOk ||
      resolver.AddSoftmax() != kTfLiteOk ||
      resolver.AddQuantize() != kTfLiteOk ||
      resolver.AddDequantize() != kTfLiteOk ||
      resolver.AddReshape() != kTfLiteOk) {
    return false;
  }
  static tflite::MicroErrorReporter reporter;
  static tflite::MicroInterpreter instance(model, resolver, arena, sizeof(arena), &reporter);
  if (instance.AllocateTensors() != kTfLiteOk) {
    return false;
  }
  interpreter = &instance;
  return true;
}

static bool writeInput(TfLiteTensor *tensor, int i, float value) {
  if (tensor->type == kTfLiteFloat32) {
    tensor->data.f[i] = value;
  } else if (tensor->type == kTfLiteInt8 && tensor->params.scale > 0) {
    long quantized = lroundf(value / tensor->params.scale) + tensor->params.zero_point;
    tensor->data.int8[i] = (int8_t)constrain(quantized, -128L, 127L);
  } else {
    return false;
  }
  return true;
}

static float outputValue(TfLiteTensor *tensor, int i) {
  if (tensor->type == kTfLiteFloat32) {
    return tensor->data.f[i];
  }
  if (tensor->type == kTfLiteInt8 && tensor->params.scale > 0) {
    return (tensor->data.int8[i] - tensor->params.zero_point) * tensor->params.scale;
  }
  return NAN;
}

static bool extractFeatures(float *features) {
  if (count < 10) {
    return false;
  }
  float temp = 0;
  float hum = 0;
  float light = 0;
  float lightSquared = 0;
  float pir = 0;
  float first = 0;
  float last = 0;
  int validCount = 0;
  for (int i = 0; i < 10; ++i) {
    const Sample &sample = window[(next + i) % 10];
    if (!sample.valid) {
      continue;
    }
    if (!validCount) {
      first = sample.temp;
    }
    last = sample.temp;
    ++validCount;
    temp += sample.temp;
    hum += sample.hum;
    light += sample.light;
    lightSquared += sample.light * sample.light;
    pir += sample.pir;
  }
  if (validCount < 5) {
    return false;
  }
  features[0] = temp / validCount;
  features[1] = hum / validCount;
  features[2] = light / validCount;
  features[3] = sqrtf(fmaxf(0, lightSquared / validCount -
                            (light / validCount) * (light / validCount)));
  features[4] = pir / validCount;
  features[5] = (last - first) / (validCount - 1);
  return true;
}

static void runInference(TelemetryPacket &packet, const float *features) {
  if (!setupModel()) {
    return;
  }
  TfLiteTensor *input = interpreter->input(0);
  TfLiteTensor *output = interpreter->output(0);
  if (input->bytes < 6 * (input->type == kTfLiteFloat32 ? sizeof(float) : 1) ||
      output->bytes < 2 * (output->type == kTfLiteFloat32 ? sizeof(float) : 1)) {
    return;
  }
  for (int i = 0; i < 6; ++i) {
    if (g_feature_std[i] == 0 ||
        !writeInput(input, i, (features[i] - g_feature_mean[i]) / g_feature_std[i])) {
      return;
    }
  }
  uint32_t start = micros();
  if (interpreter->Invoke() != kTfLiteOk) {
    return;
  }
  uint32_t elapsed = micros() - start;
  float idle = outputValue(output, 0);
  float active = outputValue(output, 1);
  if (!isfinite(idle) || !isfinite(active)) {
    return;
  }
  packet.tinyml_confidence = fmaxf(idle, active);
  packet.tinyml_prediction = packet.tinyml_confidence < 0.6f ? TINYML_UNCERTAIN :
                             (active > idle ? TINYML_ACTIVE : TINYML_IDLE);
  packet.flags |= TF_TINYML_VALID;
  Serial.printf("[tinyml] label=%s conf=%.2f t=%luus arena=%uB\n",
                packet.tinyml_prediction == TINYML_ACTIVE ? "ACTIVE" :
                packet.tinyml_prediction == TINYML_IDLE ? "IDLE" : "UNCERTAIN",
                packet.tinyml_confidence, (unsigned long)elapsed,
                (unsigned)interpreter->arena_used_bytes());
}
#endif

void tinymlSample(TelemetryPacket &packet) {
  window[next] = {packet.temperature, packet.humidity, packet.light_raw / 4095.0f,
                  packet.pir, (uint8_t)((packet.flags & (TF_TEMP_VALID | TF_LIGHT_VALID)) ==
                                        (TF_TEMP_VALID | TF_LIGHT_VALID))};
  next = (next + 1) % 10;
  if (count < 10) {
    ++count;
  }
  packet.tinyml_prediction = TINYML_NONE;
#if TINYML_MODEL_AVAILABLE || defined(TINYML_FORCE_COMPILE)
  float features[6];
  if (extractFeatures(features)) {
    runInference(packet, features);
  }
#endif
}
