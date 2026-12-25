#include <chrono>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>

#include <xrt/experimental/xrt_ip.h>
#include <xrt/xrt_device.h>

namespace {
constexpr uint32_t idle = 0;
constexpr uint32_t busy = 1;
constexpr uint32_t complete = 2;
constexpr uint32_t expected_id = 0x50554601;
constexpr uint32_t placements = 16;
constexpr uint32_t repeats = 11;

void collect(xrt::ip& kernel, uint32_t command)
{
    using namespace std::chrono;
    using namespace std::chrono_literals;

    const uint32_t initial = kernel.read_register(0);
    if (initial != idle && initial != complete)
        throw std::runtime_error("measurement engine is busy");

    const auto start = steady_clock::now();
    kernel.write_register(0x10, command);
    // Observe a new batch before accepting its result registers.
    while (kernel.read_register(0) != busy) {
        if (steady_clock::now() - start > 100ms)
            throw std::runtime_error("FPGA did not acknowledge a new measurement");
        std::this_thread::sleep_for(20us);
    }
    while (kernel.read_register(0) != complete) {
        if (steady_clock::now() - start > 30s)
            throw std::runtime_error("FPGA measurement command timed out");
        std::this_thread::sleep_for(2ms);
    }
    const auto elapsed = duration_cast<microseconds>(steady_clock::now() - start).count();
    const auto planned = command <= 2 ? 32u : 10000u;
    const auto accepted = kernel.read_register(0x18);
    const auto skipped = kernel.read_register(0x1c);
    const auto errors = kernel.read_register(0x20);
    if (accepted > planned || skipped != planned - accepted ||
        errors < 2 * skipped || errors > accepted + 2 * skipped)
        throw std::runtime_error("FPGA reported inconsistent challenge counts");

    uint32_t reliability[placements], majority_ones[placements];
    uint32_t uniqueness[placements][placements] = {};
    for (uint32_t p = 0; p < placements; ++p) {
        reliability[p] = kernel.read_register(0x100 + 4 * p);
        majority_ones[p] = kernel.read_register(0x140 + 4 * p);
        if (reliability[p] > accepted * (repeats / 2) || majority_ones[p] > accepted)
            throw std::runtime_error("FPGA reported an out-of-range placement count");
        for (uint32_t q = p + 1; q < placements; ++q) {
            uniqueness[p][q] = kernel.read_register(0x400 + 4 * (placements * p + q));
            if (uniqueness[p][q] > accepted)
                throw std::runtime_error("FPGA reported an out-of-range placement pair count");
        }
    }

    std::cout << "{\"planned\":" << planned << ",\"accepted\":" << accepted
              << ",\"skipped\":" << skipped << ",\"failed_pulses\":" << errors
              << ",\"elapsed_us\":" << elapsed << ",\"placements\":[";
    for (uint32_t p = 0; p < placements; ++p) {
        std::cout << (p == 0 ? "" : ",") << '[' << reliability[p] << ',' << majority_ones[p] << ']';
    }
    std::cout << "],\"pairs\":[";
    for (uint32_t p = 0; p < placements; ++p) {
        for (uint32_t q = p + 1; q < placements; ++q)
            std::cout << (p == 0 && q == 1 ? "" : ",") << '[' << p << ',' << q << ',' << uniqueness[p][q] << ']';
    }
    std::cout << "]}\n";
}
} // namespace

int main(int argc, char** argv)
{
    try {
        if (argc != 4)
            throw std::runtime_error("usage: collect IMAGE BDF load|apuf-check|ffpuf-check|apuf|ffpuf");
        const std::string action = argv[3];
        uint32_t command = 0;
        if (action == "apuf-check")
            command = 1;
        else if (action == "ffpuf-check")
            command = 2;
        else if (action == "apuf")
            command = 3;
        else if (action == "ffpuf")
            command = 4;
        else if (action != "load")
            throw std::runtime_error("unknown measurement command");

        const xrt::xclbin image{std::string{argv[1]}};
        xrt::device device{std::string{argv[2]}};
        const auto uuid = action == "load" ? device.load_xclbin(image) : device.get_xclbin_uuid();
        if (uuid != image.get_uuid())
            throw std::runtime_error("the requested PUF image is not loaded");
        if (action != "load")
            device.register_xclbin(image);
        xrt::ip kernel{device, uuid, "puf_quality"};
        if (kernel.read_register(4) != expected_id)
            throw std::runtime_error("board register interface did not identify the PUF image");
        if (command != 0)
            collect(kernel, command);
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
