// Host tests for experiments/update-partition-label/update_label_repro/repro_core.h.
// Build and run: scripts/run-tests.sh (or see that script for the c++ command).
// With "--dump-pattern N" prints case N's pattern as hex and its CRC-32, for the
// cross-language test against scripts/verify_readback.py.
#include "repro_core.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <vector>

using namespace repro;

static int gFailures = 0;
static int gChecks = 0;

#define CHECK(cond)                                                \
  do {                                                             \
    gChecks++;                                                     \
    if (!(cond)) {                                                 \
      gFailures++;                                                 \
      fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
    }                                                              \
  } while (0)

static std::vector<uint8_t> erased(size_t n) { return std::vector<uint8_t>(n, 0xFF); }

static std::vector<uint8_t> withPattern(size_t n, unsigned caseNo) {
  std::vector<uint8_t> v = erased(n);
  fillPattern(v.data(), caseNo);
  return v;
}

static Content classifyChunks(const std::vector<uint8_t> &v, size_t chunk, unsigned *caseOut = NULL, uint32_t *crcOut = NULL) {
  Classifier c;
  c.begin();
  for (size_t off = 0; off < v.size(); off += chunk) {
    size_t n = v.size() - off < chunk ? v.size() - off : chunk;
    c.update(v.data() + off, n);
  }
  if (caseOut) *caseOut = c.patternCase;
  if (crcOut) *crcOut = c.crc;
  return c.result();
}

static void testCrc32() {
  const char *s = "123456789";
  CHECK(crc32Update(0, (const uint8_t *)s, 9) == 0xCBF43926u);
  uint32_t chunked = crc32Update(crc32Update(0, (const uint8_t *)s, 4), (const uint8_t *)s + 4, 5);
  CHECK(chunked == 0xCBF43926u);
  CHECK(crc32Update(0, NULL, 0) == 0u);
}

static void testPattern() {
  uint8_t a[kPatternLen], b[kPatternLen];
  fillPattern(a, 12);
  CHECK(memcmp(a, "UPDLABEL CASE 12", kHeaderLen) == 0);
  fillPattern(b, 12);
  CHECK(memcmp(a, b, kPatternLen) == 0);
  fillPattern(b, 11);
  CHECK(memcmp(a + kHeaderLen, b + kHeaderLen, kPatternLen - kHeaderLen) != 0);
  bool allFF = true;
  for (size_t i = 0; i < kPatternLen; i++) allFF = allFF && a[i] == 0xFF;
  CHECK(!allFF);
  fillPattern(a, 7);
  CHECK(memcmp(a, "UPDLABEL CASE 07", kHeaderLen) == 0);
}

static void testClassifier() {
  const size_t kPart = 0x10000;
  unsigned which = 0;
  uint32_t crc = 0;

  CHECK(classifyChunks(erased(kPart), kPatternLen) == CONTENT_ERASED);

  std::vector<uint8_t> p = withPattern(kPart, 12);
  CHECK(classifyChunks(p, kPatternLen, &which, &crc) == CONTENT_PATTERN);
  CHECK(which == 12);
  CHECK(crc == crc32Update(0, p.data(), p.size()));
  // Chunk size must not matter once the first chunk holds the header.
  CHECK(classifyChunks(p, 512, &which) == CONTENT_PATTERN && which == 12);

  std::vector<uint8_t> flipped = p;
  flipped[100] ^= 0x01;
  CHECK(classifyChunks(flipped, kPatternLen) == CONTENT_OTHER);

  std::vector<uint8_t> tail = p;
  tail[kPart - 1] = 0x00;
  CHECK(classifyChunks(tail, kPatternLen) == CONTENT_OTHER);

  std::vector<uint8_t> secondSector = p;
  secondSector[kPatternLen] = 0xA5;
  CHECK(classifyChunks(secondSector, kPatternLen) == CONTENT_OTHER);

  CHECK(classifyChunks(std::vector<uint8_t>(kPart, 0x00), kPatternLen) == CONTENT_OTHER);

  // Header of one case with the body of another.
  std::vector<uint8_t> mixed = withPattern(kPart, 11);
  memcpy(mixed.data(), "UPDLABEL CASE 12", kHeaderLen);
  CHECK(classifyChunks(mixed, kPatternLen) == CONTENT_OTHER);

  // Case numbers outside 1..99 are not valid headers.
  std::vector<uint8_t> zero = withPattern(kPart, 0);
  CHECK(classifyChunks(zero, kPatternLen) == CONTENT_OTHER);

  // A partition shorter than one pattern cannot hold it.
  std::vector<uint8_t> shortPart(kPatternLen / 2, 0xFF);
  fillPattern(p.data(), 3);
  memcpy(shortPart.data(), p.data(), shortPart.size());
  CHECK(classifyChunks(shortPart, kPatternLen) == CONTENT_OTHER);

  // Exactly one sector holding the pattern is recognised.
  CHECK(classifyChunks(withPattern(kPatternLen, 5), kPatternLen, &which) == CONTENT_PATTERN && which == 5);
}

static const PartInfo kGood[] = {
  {"first", kSubtypeSpiffs, 0x190000, 0x10000},
  {"second", kSubtypeSpiffs, 0x1A0000, 0x10000},
  {"fat", kSubtypeFat, 0x1B0000, 0x10000},
  {"littlefs", kSubtypeLittlefs, 0x1C0000, 0x10000},
};

static const char *layout(const std::vector<PartInfo> &v) {
  static char reason[64];
  reason[0] = '\0';
  return checkLayout(v.data(), v.size(), reason, sizeof(reason));
}

static bool reasonIs(const char *got, const char *want) { return got != NULL && strcmp(got, want) == 0; }

static void testLayout() {
  std::vector<PartInfo> good(kGood, kGood + 4);
  CHECK(layout(good) == NULL);

  std::vector<PartInfo> reordered = {kGood[3], kGood[1], kGood[0], kGood[2]};
  CHECK(layout(reordered) == NULL);

  std::vector<PartInfo> missing(kGood, kGood + 3);
  CHECK(reasonIs(layout(missing), "missing_partition:littlefs"));

  CHECK(reasonIs(layout(std::vector<PartInfo>()), "missing_partition:first"));

  // The default Arduino tables name their SPIFFS partition "spiffs".
  std::vector<PartInfo> extra = good;
  extra.push_back({"spiffs", kSubtypeSpiffs, 0x200000, 0x10000});
  CHECK(reasonIs(layout(extra), "unexpected_fs_partition:spiffs"));

  std::vector<PartInfo> dup = good;
  dup.push_back(kGood[0]);
  CHECK(reasonIs(layout(dup), "duplicate_label:first"));

  std::vector<PartInfo> wrongSub = good;
  wrongSub[2].subtype = kSubtypeSpiffs;
  CHECK(reasonIs(layout(wrongSub), "wrong_subtype:fat"));

  std::vector<PartInfo> tiny = good;
  tiny[1].size = kPatternLen;
  CHECK(reasonIs(layout(tiny), "bad_geometry:second"));

  std::vector<PartInfo> unaligned = good;
  unaligned[0].offset += 0x100;
  CHECK(reasonIs(layout(unaligned), "bad_geometry:first"));

  std::vector<PartInfo> oddSize = good;
  oddSize[3].size = 0x10000 + 0x800;
  CHECK(reasonIs(layout(oddSize), "bad_geometry:littlefs"));

  std::vector<PartInfo> nullLabel = good;
  nullLabel.push_back({NULL, kSubtypeFat, 0x300000, 0x10000});
  CHECK(reasonIs(layout(nullLabel), "unexpected_fs_partition:?"));

  CHECK(isFileSystemSubtype(kSubtypeFat) && isFileSystemSubtype(kSubtypeSpiffs) && isFileSystemSubtype(kSubtypeLittlefs));
  CHECK(!isFileSystemSubtype(0x02) && !isFileSystemSubtype(0x80) && !isFileSystemSubtype(0x84));
}

static void testVerdicts() {
  const int kNoPartition = 10;
  const int second = testPartitionIndex("second");
  const int first = testPartitionIndex("first");
  CHECK(first == 0 && second == 1 && testPartitionIndex("fat") == 2 && testPartitionIndex("littlefs") == 3);
  CHECK(testPartitionIndex("missing") == -1 && testPartitionIndex(NULL) == -1);

  Observation correct = {true, 1, second, 0};
  CHECK(judge(correct, second) == VERDICT_CORRECT_PARTITION);
  CHECK(passes(VERDICT_CORRECT_PARTITION, second, 0, kNoPartition));

  Observation wrong = {true, 1, first, 0};
  CHECK(judge(wrong, second) == VERDICT_WRONG_PARTITION);
  CHECK(!passes(VERDICT_WRONG_PARTITION, second, 0, kNoPartition));

  // Any write is wrong when the contract expects rejection.
  CHECK(judge(wrong, -1) == VERDICT_WRONG_PARTITION);
  CHECK(!passes(VERDICT_WRONG_PARTITION, -1, 0, kNoPartition));

  Observation rejected = {false, 0, -1, 0};
  CHECK(judge(rejected, -1) == VERDICT_UPDATE_FAIL);
  CHECK(passes(VERDICT_UPDATE_FAIL, -1, kNoPartition, kNoPartition));
  CHECK(!passes(VERDICT_UPDATE_FAIL, -1, 11, kNoPartition));
  CHECK(judge(rejected, second) == VERDICT_UPDATE_FAIL);
  CHECK(!passes(VERDICT_UPDATE_FAIL, second, kNoPartition, kNoPartition));

  Observation failWithWrite = {false, 1, first, 0};
  CHECK(judge(failWithWrite, second) == VERDICT_UPDATE_FAIL_WITH_WRITE);
  CHECK(!passes(VERDICT_UPDATE_FAIL_WITH_WRITE, -1, kNoPartition, kNoPartition));

  Observation noWrite = {true, 0, -1, 0};
  CHECK(judge(noWrite, second) == VERDICT_NO_WRITE);
  CHECK(judge(noWrite, -1) == VERDICT_NO_WRITE);

  Observation multiple = {true, 2, second, 0};
  CHECK(judge(multiple, second) == VERDICT_MULTIPLE_WRITES);

  Observation other = {true, 1, second, 1};
  CHECK(judge(other, second) == VERDICT_UNEXPECTED_CONTENT);
  Observation otherFail = {false, 0, -1, 1};
  CHECK(judge(otherFail, -1) == VERDICT_UNEXPECTED_CONTENT);

  CHECK(strcmp(verdictName(VERDICT_SKIPPED), "SKIPPED") == 0);
  CHECK(strcmp(verdictName(VERDICT_SETUP_FAIL), "SETUP_FAIL") == 0);
}

static int dumpPattern(const char *arg) {
  unsigned n = (unsigned)strtoul(arg, NULL, 10);
  uint8_t buf[kPatternLen];
  fillPattern(buf, n);
  for (size_t i = 0; i < kPatternLen; i++) printf("%02x", buf[i]);
  printf("\n%08x\n", crc32Update(0, buf, kPatternLen));
  return 0;
}

int main(int argc, char **argv) {
  if (argc == 3 && strcmp(argv[1], "--dump-pattern") == 0) {
    return dumpPattern(argv[2]);
  }
  testCrc32();
  testPattern();
  testClassifier();
  testLayout();
  testVerdicts();
  printf("repro_core host tests: %d checks, %d failures\n", gChecks, gFailures);
  return gFailures == 0 ? 0 : 1;
}
