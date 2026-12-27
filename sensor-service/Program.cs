using System.Globalization;
using LibreHardwareMonitor.Hardware;
using System.Management;
using Microsoft.Extensions.Hosting.WindowsServices;

var builder = WebApplication.CreateBuilder(args);
builder.Host.UseWindowsService(options =>
{
    options.ServiceName = "PULSEHardwareSensors";
});
builder.WebHost.UseUrls("http://127.0.0.1:18085");
builder.Services.AddSingleton<HardwareReader>();
builder.Services.AddHostedService(sp => sp.GetRequiredService<HardwareReader>());
var app = builder.Build();

app.MapGet("/health", () => Results.Json(new { ok = true, service = "PULSE Hardware Sensor Service" }));
app.MapGet("/data.json", (HardwareReader reader) => Results.Json(reader.GetSnapshot()));
app.MapGet("/hardware.json", () => Results.Json(HardwareInventory.Read()));
app.MapGet("/", () => Results.Redirect("/data.json"));
app.Run();

sealed class HardwareReader : BackgroundService
{
    private readonly ILogger<HardwareReader> _logger;
    private readonly object _gate = new();
    private readonly Computer _computer = new()
    {
        IsCpuEnabled = true,
        IsGpuEnabled = true,
        IsMemoryEnabled = true,
        IsMotherboardEnabled = true,
        IsControllerEnabled = true,
        IsStorageEnabled = true
    };
    private object _snapshot = new
    {
        Text = "PULSE Hardware Sensor Service",
        Children = Array.Empty<object>()
    };

    public HardwareReader(ILogger<HardwareReader> logger) => _logger = logger;

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        try
        {
            _computer.Open();
            _logger.LogInformation("LibreHardwareMonitorLib initialized.");
            while (!stoppingToken.IsCancellationRequested)
            {
                try
                {
                    lock (_gate)
                    {
                        foreach (IHardware hardware in _computer.Hardware)
                            UpdateTree(hardware);
                        _snapshot = BuildTree();
                    }
                }
                catch (Exception ex)
                {
                    _logger.LogWarning(ex, "Sensor refresh failed.");
                }
                await Task.Delay(TimeSpan.FromSeconds(1), stoppingToken);
            }
        }
        catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested) { }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Sensor service could not initialize hardware access.");
            throw;
        }
        finally
        {
            try { _computer.Close(); } catch { }
        }
    }

    private static void UpdateTree(IHardware hardware)
    {
        hardware.Update();
        foreach (IHardware child in hardware.SubHardware)
            UpdateTree(child);
    }

    private object GetHardwareNode(IHardware hardware)
    {
        var children = new List<object>();
        foreach (ISensor sensor in hardware.Sensors)
        {
            if (sensor.Value is float value)
            {
                children.Add(new
                {
                    Text = sensor.Name,
                    Type = sensor.SensorType.ToString(),
                    Value = value.ToString("0.###", CultureInfo.InvariantCulture),
                    Children = Array.Empty<object>()
                });
            }
        }
        foreach (IHardware child in hardware.SubHardware)
            children.Add(GetHardwareNode(child));

        return new
        {
            Text = hardware.Name,
            Type = hardware.HardwareType.ToString(),
            Children = children
        };
    }

    private object BuildTree()
    {
        return new
        {
            Text = Environment.MachineName,
            Children = _computer.Hardware.Select(GetHardwareNode).ToArray()
        };
    }

    public object GetSnapshot()
    {
        lock (_gate) return _snapshot;
    }
}


static class HardwareInventory
{
    private static List<Dictionary<string, string>> Query(string className, params string[] properties)
    {
        var rows = new List<Dictionary<string, string>>();
        try
        {
            var fields = string.Join(",", properties);
            using var searcher = new ManagementObjectSearcher($"SELECT {fields} FROM {className}");
            using var results = searcher.Get();
            foreach (ManagementObject item in results)
            {
                var row = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                foreach (var field in properties)
                {
                    try
                    {
                        var value = item[field];
                        if (value is Array array)
                            row[field] = string.Join(", ", array.Cast<object>().Select(x => x?.ToString()).Where(x => !string.IsNullOrWhiteSpace(x)));
                        else
                            row[field] = value?.ToString()?.Trim() ?? "";
                    }
                    catch { row[field] = ""; }
                }
                if (row.Values.Any(x => !string.IsNullOrWhiteSpace(x)))
                    rows.Add(row);
            }
        }
        catch { }
        return rows;
    }

    private static string First(List<Dictionary<string, string>> rows, string key, string fallback = "Не определено")
    {
        return rows.Select(x => x.GetValueOrDefault(key, "")).FirstOrDefault(x => !string.IsNullOrWhiteSpace(x)) ?? fallback;
    }

    public static object Read()
    {
        var cpu = Query("Win32_Processor", "Name", "Manufacturer", "NumberOfCores", "NumberOfLogicalProcessors", "MaxClockSpeed");
        var board = Query("Win32_BaseBoard", "Manufacturer", "Product", "Version");
        var gpu = Query("Win32_VideoController", "Name", "DriverVersion", "AdapterRAM", "VideoProcessor");
        var memory = Query("Win32_PhysicalMemory", "Manufacturer", "PartNumber", "Capacity", "Speed", "ConfiguredClockSpeed", "DeviceLocator");
        var disks = Query("Win32_DiskDrive", "Model", "Manufacturer", "InterfaceType", "MediaType", "Size", "SerialNumber");
        var bios = Query("Win32_BIOS", "Manufacturer", "SMBIOSBIOSVersion", "ReleaseDate");
        var os = Query("Win32_OperatingSystem", "Caption", "Version", "BuildNumber");
        return new
        {
            computer = Environment.MachineName,
            cpu = new
            {
                name = First(cpu, "Name"),
                manufacturer = First(cpu, "Manufacturer", ""),
                cores = First(cpu, "NumberOfCores", ""),
                threads = First(cpu, "NumberOfLogicalProcessors", ""),
                max_clock_mhz = First(cpu, "MaxClockSpeed", "")
            },
            motherboard = new
            {
                manufacturer = First(board, "Manufacturer"),
                model = First(board, "Product"),
                version = First(board, "Version", "")
            },
            gpu = gpu.Select(x => new
            {
                name = x.GetValueOrDefault("Name", "Не определено"),
                driver = x.GetValueOrDefault("DriverVersion", ""),
                memory_bytes = x.GetValueOrDefault("AdapterRAM", ""),
                video_processor = x.GetValueOrDefault("VideoProcessor", "")
            }).ToArray(),
            memory = memory.Select(x => new
            {
                manufacturer = x.GetValueOrDefault("Manufacturer", ""),
                part_number = x.GetValueOrDefault("PartNumber", "").Trim(),
                capacity_bytes = x.GetValueOrDefault("Capacity", ""),
                speed_mhz = x.GetValueOrDefault("ConfiguredClockSpeed", x.GetValueOrDefault("Speed", "")),
                slot = x.GetValueOrDefault("DeviceLocator", "")
            }).ToArray(),
            disks = disks.Select(x => new
            {
                model = x.GetValueOrDefault("Model", "Не определено"),
                manufacturer = x.GetValueOrDefault("Manufacturer", ""),
                interface_type = x.GetValueOrDefault("InterfaceType", ""),
                media_type = x.GetValueOrDefault("MediaType", ""),
                size_bytes = x.GetValueOrDefault("Size", "")
            }).ToArray(),
            bios = new
            {
                manufacturer = First(bios, "Manufacturer", ""),
                version = First(bios, "SMBIOSBIOSVersion", "")
            },
            operating_system = new
            {
                name = First(os, "Caption"),
                version = First(os, "Version", ""),
                build = First(os, "BuildNumber", "")
            },
            source = "Windows WMI + LibreHardwareMonitor",
            captured_at_utc = DateTimeOffset.UtcNow
        };
    }
}
