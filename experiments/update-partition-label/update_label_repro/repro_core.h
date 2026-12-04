// Pure logic for update_label_repro: synthetic patterns, CRC-32, partition
// content classification, layout guard and case verdicts. No Arduino or
// ESP-IDF dependencies, so host tests compile this header unchanged.
#pragma once

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace repro {

// One flash sector. Update.write() buffers exactly one sector before it
// erases and programs it, so a 4 KiB update touches one sector only.
static const size_t kPatternLen = 4096;
static const size_t kHeaderLen = 16;
static const unsigned kMaxCase = 99;

// ESP-IDF data partition subtypes (esp_partition.h; gen_esp32part.py).
static const uint8_t kSubtypeFat = 0x81;
static const uint8_t kSubtypeSpiffs = 0x82;
static const uint8_t kSubtypeLittlefs = 0x83;

struct TestPartition {
  const char *label;
  uint8_t subtype;
};

// The only file system partitions the test layout may contain. Every
// partition Update.begin() could select for a file system command is one of
// these, so a misdirected update can only land in a disposable partition.
static const TestPartition kTestPartitions[] = {
  {"first", kSubtypeSpiffs},
  {"second", kSubtypeSpiffs},
  {"fat", kSubtypeFat},
  {"littlefs", kSubtypeLittlefs},
};
static const size_t kNumTestPartitions = sizeof(kTestPartitions) / sizeof(kTestPartitions[0]);

inline bool isFileSystemSubtype(uint8_t subtype) {
  return subtype == kSubtypeFat || subtype == kSubtypeSpiffs || subtype == kSubtypeLittlefs;
}

inline int testPartitionIndex(const char *label) {
  for (size_t i = 0; i < kNumTestPartitions; i++) {
    if (label && strcmp(label, kTestPartitions[i].label) == 0) {
      return (int)i;
    }
  }
  return -1;
}

// Pattern for case_no (1..99): an ASCII header "UPDLABEL CASE nn" followed by
// a case-dependent ramp. Never all 0xFF, because Update skips writing blocks
// that are entirely 0xFF.
inline uint8_t patternByte(unsigned case_no, size_t i) {
  if (i < kHeaderLen) {
    char header[kHeaderLen + 1];
    snprintf(header, sizeof(header), "UPDLABEL CASE %02u", case_no % 100);
    return (uint8_t)header[i];
  }
  return (uint8_t)((i * 7u + case_no * 29u) & 0xFFu);
}

inline void fillPattern(uint8_t *buf, unsigned case_no) {
  for (size_t i = 0; i < kPatternLen; i++) {
    buf[i] = patternByte(case_no, i);
  }
}

// zlib-compatible CRC-32 (reflected, polynomial 0xEDB88320). Start with 0 and
// feed chunks; the result equals Python's zlib.crc32 over the same bytes.
inline uint32_t crc32Update(uint32_t crc, const uint8_t *data, size_t len) {
  crc = ~crc;
  for (size_t i = 0; i < len; i++) {
    crc ^= data[i];
    for (int bit = 0; bit < 8; bit++) {
      crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
    }
  }
  return ~crc;
}

enum Content {
  CONTENT_ERASED,   // every byte 0xFF
  CONTENT_PATTERN,  // a case pattern in the first sector, the rest 0xFF
  CONTENT_OTHER,    // anything else
};

// Streaming classifier over a whole partition, fed in order from offset 0.
struct Classifier {
  size_t pos;
  bool allErased;
  bool patternOk;
  unsigned patternCase;
  uint32_t crc;

  void begin() {
    pos = 0;
    allErased = true;
    patternOk = true;
    patternCase = 0;
    crc = 0;
  }

  void update(const uint8_t *data, size_t len) {
    crc = crc32Update(crc, data, len);
    for (size_t i = 0; i < len; i++, pos++) {
      uint8_t b = data[i];
      if (b != 0xFF) {
        allErased = false;
      }
      if (!patternOk) {
        continue;
      }
      if (pos == 0) {
        patternCase = parseHeaderCase(data, len);
        patternOk = patternCase != 0;
      }
      if (!patternOk) {
        continue;
      }
      if (pos < kPatternLen) {
        patternOk = b == patternByte(patternCase, pos);
      } else {
        patternOk = b == 0xFF;
      }
    }
  }

  Content result() const {
    if (allErased) {
      return CONTENT_ERASED;
    }
    if (patternOk && pos >= kPatternLen) {
      return CONTENT_PATTERN;
    }
    return CONTENT_OTHER;
  }

  // 0 when the first chunk does not start with a valid header.
  static unsigned parseHeaderCase(const uint8_t *data, size_t len) {
    static const char kPrefix[] = "UPDLABEL CASE ";
    const size_t prefixLen = sizeof(kPrefix) - 1;
    if (len < kHeaderLen || memcmp(data, kPrefix, prefixLen) != 0) {
      return 0;
    }
    uint8_t tens = data[prefixLen], ones = data[prefixLen + 1];
    if (tens < '0' || tens > '9' || ones < '0' || ones > '9') {
      return 0;
    }
    // Two digits cap the number at kMaxCase; "00" yields 0, which already
    // means "no valid header".
    return (unsigned)(tens - '0') * 10u + (unsigned)(ones - '0');
  }
};

struct PartInfo {
  const char *label;
  uint8_t subtype;
  uint32_t offset;
  uint32_t size;
};

// Fail-closed guard, run before anything is erased. fsParts must list every
// data partition with a file system subtype on the running table. Returns
// NULL when that set is exactly kTestPartitions, otherwise a reason (copied
// into reason[]) and the sketch must not erase anything.
inline const char *checkLayout(const PartInfo *fsParts, size_t n, char *reason, size_t reasonLen) {
  bool seen[kNumTestPartitions] = {};
  for (size_t i = 0; i < n; i++) {
    const PartInfo &p = fsParts[i];
    int idx = testPartitionIndex(p.label);
    if (idx < 0) {
      snprintf(reason, reasonLen, "unexpected_fs_partition:%s", p.label ? p.label : "?");
      return reason;
    }
    if (seen[idx]) {
      snprintf(reason, reasonLen, "duplicate_label:%s", p.label);
      return reason;
    }
    seen[idx] = true;
    if (p.subtype != kTestPartitions[idx].subtype) {
      snprintf(reason, reasonLen, "wrong_subtype:%s", p.label);
      return reason;
    }
    // At least two sectors, so "the rest stays erased" is checked, and
    // sector-aligned so whole-partition erases are exact.
    if (p.size < 2 * kPatternLen || p.size % kPatternLen != 0 || p.offset % kPatternLen != 0) {
      snprintf(reason, reasonLen, "bad_geometry:%s", p.label);
      return reason;
    }
  }
  for (size_t i = 0; i < kNumTestPartitions; i++) {
    if (!seen[i]) {
      snprintf(reason, reasonLen, "missing_partition:%s", kTestPartitions[i].label);
      return reason;
    }
  }
  return NULL;
}

enum Verdict {
  VERDICT_CORRECT_PARTITION,       // update ok, pattern only in the expected partition
  VERDICT_WRONG_PARTITION,         // update ok, pattern only in another partition
  VERDICT_UPDATE_FAIL,             // update reported failure, nothing written
  VERDICT_UPDATE_FAIL_WITH_WRITE,  // update reported failure, yet a partition changed
  VERDICT_NO_WRITE,                // update reported success, nothing written
  VERDICT_MULTIPLE_WRITES,         // the pattern landed in more than one partition
  VERDICT_UNEXPECTED_CONTENT,      // a partition holds neither erased flash nor this case's pattern
  VERDICT_SETUP_FAIL,              // preconditions failed; the case did not run
  VERDICT_SKIPPED,                 // the command does not exist in this core
};

inline const char *verdictName(Verdict v) {
  switch (v) {
    case VERDICT_CORRECT_PARTITION:      return "CORRECT_PARTITION";
    case VERDICT_WRONG_PARTITION:        return "WRONG_PARTITION";
    case VERDICT_UPDATE_FAIL:            return "UPDATE_FAIL";
    case VERDICT_UPDATE_FAIL_WITH_WRITE: return "UPDATE_FAIL_WITH_WRITE";
    case VERDICT_NO_WRITE:               return "NO_WRITE";
    case VERDICT_MULTIPLE_WRITES:        return "MULTIPLE_WRITES";
    case VERDICT_UNEXPECTED_CONTENT:     return "UNEXPECTED_CONTENT";
    case VERDICT_SETUP_FAIL:             return "SETUP_FAIL";
    case VERDICT_SKIPPED:                return "SKIPPED";
  }
  return "UNKNOWN";
}

// What one case observed after its update attempt, across all test partitions.
struct Observation {
  bool updateOk;     // begin() true, write() wrote everything, end(true) true
  int patternCount;  // partitions holding exactly this case's pattern
  int patternIndex;  // test-partition index of the last one found, -1 if none
  int otherCount;    // partitions holding anything else (not erased, not this pattern)
};

// expectedIndex is the test-partition index the label contract selects, or
// -1 when the contract expects begin() to reject the label.
inline Verdict judge(const Observation &o, int expectedIndex) {
  if (o.otherCount > 0) {
    return VERDICT_UNEXPECTED_CONTENT;
  }
  if (!o.updateOk) {
    return o.patternCount == 0 ? VERDICT_UPDATE_FAIL : VERDICT_UPDATE_FAIL_WITH_WRITE;
  }
  if (o.patternCount == 0) {
    return VERDICT_NO_WRITE;
  }
  if (o.patternCount > 1) {
    return VERDICT_MULTIPLE_WRITES;
  }
  return (expectedIndex >= 0 && o.patternIndex == expectedIndex) ? VERDICT_CORRECT_PARTITION : VERDICT_WRONG_PARTITION;
}

// True when the case matches the label contract: the labelled partition
// received the data, or, for an unmatched label, begin() failed with
// UPDATE_ERROR_NO_PARTITION (errNoPartition) and nothing was written.
inline bool passes(Verdict v, int expectedIndex, int err, int errNoPartition) {
  if (expectedIndex >= 0) {
    return v == VERDICT_CORRECT_PARTITION;
  }
  return v == VERDICT_UPDATE_FAIL && err == errNoPartition;
}

}  // namespace repro
