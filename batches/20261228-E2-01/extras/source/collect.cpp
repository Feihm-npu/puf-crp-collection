#include <charconv>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>

#include <xrt/experimental/xrt_ip.h>
#include <xrt/xrt_device.h>

namespace {
constexpr uint32_t hardware_id = 0x50554605;
constexpr uint32_t max_positions = 64;
constexpr uint32_t repeats = 11;
constexpr uint32_t settle_cycles = 16;

uint64_t read_trim(const std::string& text)
{
    uint64_t trim;
    const auto result = std::from_chars(text.data(), text.data() + text.size(), trim, 16);
    if (text.size() != 11 || result.ec != std::errc{} || result.ptr != text.data() + text.size())
        throw std::runtime_error("the trim word must have 11 hexadecimal digits");
    return trim;
}

bool read_challenge(const std::string& line, uint32_t mode, uint64_t& challenge)
{
    if (line.size() != (mode == 4 ? 4 : 16))
        return false;
    const auto result = std::from_chars(line.data(), line.data() + line.size(), challenge, 16);
    return result.ec == std::errc{} && result.ptr == line.data() + line.size();
}

void set_trim(xrt::ip& kernel, uint64_t trim)
{
    kernel.write_register(0x1c, static_cast<uint32_t>(trim));
    kernel.write_register(0x20, static_cast<uint32_t>(trim >> 32));
    if (kernel.read_register(0x1c) != static_cast<uint32_t>(trim)
        || kernel.read_register(0x20) != static_cast<uint32_t>(trim >> 32))
        throw std::runtime_error("trim register readback mismatch");
}

bool measure(xrt::ip& kernel, uint64_t challenge, uint32_t mode, uint32_t& sequence)
{
    using namespace std::chrono;
    const auto deadline = steady_clock::now() + seconds(2);
    kernel.write_register(0x14, static_cast<uint32_t>(challenge));
    kernel.write_register(0x18, static_cast<uint32_t>(challenge >> 32));
    if (kernel.read_register(0x14) != static_cast<uint32_t>(challenge)
        || kernel.read_register(0x18) != static_cast<uint32_t>(challenge >> 32))
        throw std::runtime_error("challenge register readback mismatch");
    kernel.write_register(0x10, mode);
    ++sequence;
    while (steady_clock::now() < deadline) {
        const auto status = kernel.read_register(0);
        if ((status & 3) == 2 && kernel.read_register(8) == sequence)
            return (status & 4) == 0;
    }
    throw std::runtime_error("timed out waiting for a fresh FPGA result");
}
}

int main(int argc, char** argv)
{
    try {
        const std::string action = argc > 3 ? argv[3] : "";
        const bool load = action == "load";
        if (argc != (load ? 4 : 5))
            throw std::runtime_error("usage: collect IMAGE BDF load | collect IMAGE BDF MODE TRIM|sweep, with one "
                                     "hexadecimal challenge per input line, preceded by its trim word in a sweep");
        if (!load && (action.size() != 1 || action[0] < '0' || action[0] > '4'))
            throw std::runtime_error("invalid measurement mode");
        const bool sweep = !load && std::string{argv[4]} == "sweep";
        uint64_t trim = load || sweep ? 0 : read_trim(argv[4]);

        const xrt::xclbin image{std::string{argv[1]}};
        xrt::device device{std::string{argv[2]}};
        const auto uuid = load ? device.load_xclbin(image) : device.get_xclbin_uuid();
        if (uuid != image.get_uuid())
            throw std::runtime_error("requested measurement image is not active");
        if (!load)
            device.register_xclbin(image);
        xrt::ip kernel{device, uuid, "puf_quality"};
        const uint32_t timing = kernel.read_register(0x0c);
        const uint32_t positions = timing & 0xff;
        if (kernel.read_register(4) != hardware_id
            || (timing >> 8) != ((settle_cycles << 8) | repeats)
            || positions < 4 || positions > max_positions || positions % 4 != 0)
            throw std::runtime_error("measurement interface or timing register mismatch");
        if (load)
            return 0;
        if (kernel.read_register(0) & 1)
            throw std::runtime_error("measurement engine is already busy");
        set_trim(kernel, trim);
        const uint32_t mode = action[0] - '0';
        auto sequence = kernel.read_register(8);
        size_t row = 0;
        for (std::string line; std::getline(std::cin, line); ++row) {
            std::string text = line;
            if (sweep) {
                if (line.size() < 12 || line[11] != ' ')
                    throw std::runtime_error("invalid sweep line " + std::to_string(row));
                const auto next = read_trim(line.substr(0, 11));
                if (next != trim)
                    set_trim(kernel, trim = next);
                text = line.substr(12);
            }
            uint64_t challenge;
            if (!read_challenge(text, mode, challenge))
                throw std::runtime_error("invalid challenge on row " + std::to_string(row));
            const bool first = measure(kernel, challenge, mode, sequence);
            if (!first && !measure(kernel, challenge, mode, sequence))
                throw std::runtime_error("race completion failed twice on row " + std::to_string(row));
            std::cout << row << ',' << line << ',' << !first;
            for (unsigned offset = 0; offset < positions / 4; ++offset) {
                const auto packed = kernel.read_register(0x100 + offset * 4);
                for (unsigned i = 0; i < 4; ++i) {
                    const auto sample = (packed >> (i * 8)) & 0xff;
                    const auto ones = sample & 15;
                    const auto tap = sample >> 4;
                    if (ones > repeats || tap > repeats || ((mode == 0 || mode == 4) && tap != 0))
                        throw std::runtime_error("invalid repeat count on row " + std::to_string(row));
                    std::cout << ',' << ones << ',' << tap;
                }
            }
            std::cout << '\n';
        }
        if (!std::cin.eof() || !std::cout)
            throw std::runtime_error("challenge stream I/O failed");
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
